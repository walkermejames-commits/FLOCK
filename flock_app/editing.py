"""Stage 2 bounded project inspection and exact-text patch approvals."""

from __future__ import annotations

import ast
import difflib
import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

MAX_FILE = 2_000_000
MAX_ACTION = 64_000
IGNORED = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", "target", ".next"}
SECRET_NAMES = re.compile(r"(^|/)(\.env($|\.)|.*\.(pem|key|p12|pfx)$|id_rsa|credentials(\.|$)|secrets?\.)", re.I)


class EditError(ValueError):
    pass


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def checked_file(root: Path | str, relative: str) -> Path:
    base = Path(root).resolve(strict=True)
    candidate_rel = Path(relative)
    if candidate_rel.is_absolute() or not candidate_rel.parts or any(part in {".", ".."} for part in candidate_rel.parts):
        raise EditError("Path must be a project-relative file path without traversal")
    if ":" in relative or "\x00" in relative or SECRET_NAMES.search(relative.replace("\\", "/")):
        raise EditError("Path is invalid or excluded as sensitive")
    if any(part.casefold() in IGNORED for part in candidate_rel.parts):
        raise EditError("Generated or dependency paths are excluded")
    current = base
    for part in candidate_rel.parts:
        current = current / part
        if current.is_symlink() or (hasattr(os.path, "isjunction") and os.path.isjunction(current)):
            raise EditError("Symlink and junction paths are excluded")
    resolved = current.resolve(strict=True)
    if not resolved.is_relative_to(base) or not resolved.is_file():
        raise EditError("Path escapes the project or is not a regular file")
    return resolved


def read_file(root: Path | str, relative: str) -> tuple[bytes, str]:
    path = checked_file(root, relative)
    content = path.read_bytes()
    if len(content) > MAX_FILE:
        raise EditError("File exceeds the 2 MB inspection limit")
    if b"\x00" in content:
        raise EditError("Binary files are excluded")
    return content, content.decode("utf-8", errors="strict")


def inspect(root: Path | str, relative: str, start: int = 1, count: int = 200) -> dict[str, Any]:
    raw, text = read_file(root, relative)
    if start < 1 or count < 1 or count > 400:
        raise EditError("Line slice must be within 1..400 lines")
    lines = text.splitlines()
    end = min(len(lines), start + count - 1)
    return {"path": relative, "sha256": digest(raw), "total_lines": len(lines), "slice": f"{start}-{end}", "text": "\n".join(f"{i}: {lines[i-1]}" for i in range(start, end + 1))}


def search(root: Path | str, query: str, limit: int = 50) -> dict[str, Any]:
    base = Path(root).resolve(strict=True)
    if not query or len(query) > 500 or limit < 1 or limit > 200:
        raise EditError("Search needs a 1-500 character query and limit 1..200")
    results: list[dict[str, Any]] = []
    scanned = omitted = 0
    for directory, dirs, files in os.walk(base, followlinks=False):
        dirs[:] = [d for d in dirs if d.casefold() not in IGNORED and not (Path(directory) / d).is_symlink() and not (hasattr(os.path, "isjunction") and os.path.isjunction(Path(directory) / d))]
        for name in files:
            rel = (Path(directory) / name).relative_to(base).as_posix()
            if SECRET_NAMES.search(rel) or Path(name).suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".sqlite", ".db", ".exe", ".dll", ".so", ".bin"}:
                omitted += 1
                continue
            try:
                raw, content = read_file(base, rel)
            except (OSError, UnicodeError, EditError):
                omitted += 1
                continue
            scanned += 1
            for number, line in enumerate(content.splitlines(), 1):
                if query.casefold() in line.casefold():
                    results.append({"path": rel, "line": number, "text": line[:500], "sha256": digest(raw)})
                    if len(results) >= limit:
                        return {"results": results, "scanned_files": scanned, "omitted_files": omitted, "truncated": True}
    return {"results": results, "scanned_files": scanned, "omitted_files": omitted, "truncated": False}


def symbols(root: Path | str, relative: str) -> list[dict[str, Any]]:
    _, content = read_file(root, relative)
    if not relative.lower().endswith(".py"):
        raise EditError("Stage 2 symbol lookup currently supports Python AST only")
    try:
        tree = ast.parse(content)
    except SyntaxError as exc:
        raise EditError(f"Python parse failed at line {exc.lineno}: {exc.msg}") from exc
    return [{"kind": "class" if isinstance(n, ast.ClassDef) else "function", "name": n.name, "line": n.lineno, "end_line": n.end_lineno} for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]


def parse_action(raw: str) -> dict[str, Any]:
    if len(raw.encode("utf-8")) > MAX_ACTION:
        raise EditError("Action JSON exceeds 64 KB")
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise EditError("Malformed action JSON") from exc
    if not isinstance(obj, dict) or set(obj) != {"version", "action", "arguments", "expected_observation", "step_id"}:
        raise EditError("Action must contain exactly version, action, arguments, expected_observation, and step_id")
    if obj["version"] != 1 or obj["action"] != "replace_exact" or not isinstance(obj["step_id"], str) or not obj["step_id"] or len(obj["step_id"]) > 100 or not isinstance(obj["expected_observation"], str) or len(obj["expected_observation"]) > 1000:
        raise EditError("Unsupported action version, action, or step_id")
    args = obj["arguments"]
    if not isinstance(args, dict) or set(args) != {"path", "old", "new", "base_sha256"}:
        raise EditError("replace_exact arguments must contain exactly path, old, new, and base_sha256")
    if not all(isinstance(args.get(k), str) for k in args) or not re.fullmatch(r"[0-9a-f]{64}", args["base_sha256"]):
        raise EditError("Action arguments have invalid types or base hash")
    if not args["old"] or args["old"] == args["new"]:
        raise EditError("Replacement needs unique non-empty old text and a different new value")
    return obj


def propose(root: Path | str, project: str, raw_action: str, state_dir: Path | str, destination_root: Path | str | None = None) -> dict[str, str]:
    action = parse_action(raw_action)
    relative = action["arguments"]["path"]
    original, _ = read_file(root, relative)
    if digest(original) != action["arguments"]["base_sha256"]:
        raise EditError("Base hash is stale; inspect the file again")
    destination = Path(destination_root).resolve(strict=True) if destination_root is not None else Path(root).resolve(strict=True)
    destination_bytes, _ = read_file(destination, relative)
    if digest(destination_bytes) != digest(original):
        raise EditError("Destination changed since the disposable copy was created")
    old = action["arguments"]["old"].encode("utf-8")
    if original.count(old) != 1:
        raise EditError("Exact old text must occur once")
    staged = original.replace(old, action["arguments"]["new"].encode("utf-8"), 1)
    staged_text = staged.decode("utf-8")
    if len(staged) > MAX_FILE:
        raise EditError("Staged file exceeds the 2 MB limit")
    verification = _retry_validator(original, staged)
    if verification.startswith("fail"):
        raise EditError(f"Independent retry_count fixture validator rejected the proposal: {verification}")
    root_abs = str(destination)
    record = {"id": uuid.uuid4().hex, "project": project, "root": root_abs, "path": relative, "base_sha256": digest(original), "new_sha256": digest(staged), "staged": staged_text, "created_at": time.time(), "step_id": action["step_id"], "expected_observation": action["expected_observation"]}
    approval = hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    record["approval"] = approval
    directory = Path(state_dir) / "proposals"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{record['id']}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    before = original.decode("utf-8").splitlines(keepends=True)
    after = staged.decode("utf-8").splitlines(keepends=True)
    return {"id": record["id"], "approval": approval, "diff": "".join(difflib.unified_diff(before, after, fromfile=relative, tofile=relative + " (staged)")), "verification": verification, "original_unchanged": "yes"}


def stage_exact(root: Path | str, raw_action: str) -> dict[str, str]:
    """Apply one exact replacement to a disposable workspace after base-hash validation."""
    action = parse_action(raw_action)
    relative = action["arguments"]["path"]
    path = checked_file(root, relative)
    before = path.read_bytes()
    if digest(before) != action["arguments"]["base_sha256"]:
        raise EditError("Staging copy changed; inspect it again")
    old = action["arguments"]["old"].encode("utf-8")
    if before.count(old) != 1:
        raise EditError("Exact old text must occur once")
    after = before.replace(old, action["arguments"]["new"].encode("utf-8"), 1)
    verdict = _retry_validator(before, after)
    if verdict.startswith("fail"):
        raise EditError(f"Independent fixture validator rejected staged patch: {verdict}")
    fd, tmp_name = tempfile.mkstemp(prefix=".flock-stage-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(after)
            tmp.flush()
            os.fsync(tmp.fileno())
        if digest(path.read_bytes()) != action["arguments"]["base_sha256"]:
            raise EditError("Staging file changed during replacement")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    return {"path": relative, "base_sha256": digest(before), "staged_sha256": digest(after), "verification": verdict}


def rank_definitions(root: Path | str, query: str, token_budget: int = 1500, max_files: int = 100) -> dict[str, Any]:
    """Rank Python definitions and callers, accounting for excerpts with a 4-char token estimate."""
    if token_budget < 100 or token_budget > 20_000:
        raise EditError("Token budget must be between 100 and 20000")
    base = Path(root).resolve(strict=True)
    terms = {part.casefold() for part in re.findall(r"[A-Za-z_][A-Za-z_0-9]*", query) if len(part) > 1}
    candidates: list[dict[str, Any]] = []
    omitted_files = omitted_excerpts = scanned = 0
    for directory, dirs, files in os.walk(base, followlinks=False):
        dirs[:] = [d for d in dirs if d.casefold() not in IGNORED and not (Path(directory) / d).is_symlink() and not (hasattr(os.path, "isjunction") and os.path.isjunction(Path(directory) / d))]
        for name in files:
            rel = (Path(directory) / name).relative_to(base).as_posix()
            if not rel.lower().endswith(".py") or SECRET_NAMES.search(rel):
                continue
            if scanned >= max_files:
                omitted_files += 1
                continue
            scanned += 1
            try:
                raw, source = read_file(base, rel)
                tree = ast.parse(source)
            except (OSError, UnicodeError, EditError, SyntaxError):
                omitted_files += 1
                continue
            lines = source.splitlines()
            defs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
            for node in defs:
                start, end = node.lineno, node.end_lineno or node.lineno
                excerpt = "\n".join(lines[start - 1:end])
                name_parts = {part for word in re.findall(r"[A-Za-z_][A-Za-z_0-9]*", node.name.casefold()) for part in word.split("_") if part}
                name_score = 8 * len(terms.intersection(name_parts))
                body_names = {part for word in re.findall(r"[A-Za-z_][A-Za-z_0-9]*", excerpt.casefold()) for part in word.split("_") if part}
                score = name_score + 2 * len(terms & body_names)
                if not terms or score:
                    callers = sum(1 for other in defs if other is not node and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == node.name for n in ast.walk(other)))
                    candidates.append({"path": rel, "name": node.name, "kind": "class" if isinstance(node, ast.ClassDef) else "function", "start": start, "end": end, "score": score + callers, "caller_count": callers, "excerpt": excerpt, "file_hash": digest(raw)})
    candidates.sort(key=lambda item: (-item["score"], item["path"], item["start"]))
    selected: list[dict[str, Any]] = []
    used_tokens = 0
    for item in candidates:
        cost = max(1, (len(item["excerpt"]) + 3) // 4)
        if used_tokens + cost > token_budget:
            omitted_excerpts += 1
            continue
        selected.append({**item, "estimated_tokens": cost})
        used_tokens += cost
    return {"results": selected, "estimated_tokens": used_tokens, "token_budget": token_budget, "omitted_files": omitted_files, "omitted_excerpts": omitted_excerpts, "scanned_files": scanned}


def _retry_validator(original: bytes, proposed: bytes) -> str:
    """Strict bundled fixture validator; generic files require manual review."""
    try:
        old_obj = json.loads(original)
        new_obj = json.loads(proposed)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return "manual review required (no trusted validator for this file)"
    if not isinstance(old_obj, dict) or not isinstance(new_obj, dict) or type(old_obj.get("retry_count")) is not int or old_obj.get("retry_count") != 3:
        return "manual review required (fixture precondition absent)"
    expected = dict(old_obj)
    expected["retry_count"] = 0
    return "pass" if json.dumps(new_obj, sort_keys=True) == json.dumps(expected, sort_keys=True) else "fail: only retry_count may change from 3 to 0"


def apply(root: Path | str, project: str, proposal_id: str, approval: str, state_dir: Path | str) -> dict[str, str]:
    _check_id(proposal_id)
    state = Path(state_dir)
    record_path = state / "proposals" / f"{proposal_id}.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    expected = record.pop("approval")
    actual = hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    record["approval"] = expected
    if project != record["project"] or str(Path(root).resolve(strict=True)) != record["root"] or approval != expected or actual != expected:
        raise EditError("Approval does not match this project, destination, proposal, or stored digest")
    file_path = checked_file(root, record["path"])
    before = file_path.read_bytes()
    if digest(before) != record["base_sha256"]:
        raise EditError("Original changed after proposal; approval is stale")
    after = record["staged"].encode("utf-8")
    if digest(after) != record["new_sha256"]:
        raise EditError("Staged content hash does not match proposal")
    backup_dir = state / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"{proposal_id}.bak"
    backup.write_bytes(before)
    journal = {"proposal_id": proposal_id, "root": record["root"], "project": project, "path": record["path"], "backup": str(backup), "before_sha256": digest(before), "after_sha256": digest(after), "state": "prepared", "time": time.time()}
    journal_path = state / f"journal-{proposal_id}.json"
    journal_path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".flock-apply-", dir=file_path.parent)
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(after)
            tmp.flush()
            os.fsync(tmp.fileno())
        if digest(file_path.read_bytes()) != record["base_sha256"]:
            raise EditError("Original changed immediately before apply")
        os.replace(tmp_name, file_path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    journal["state"] = "applied"
    journal_path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
    return {"state": "applied", "path": record["path"], "before_sha256": journal["before_sha256"], "after_sha256": journal["after_sha256"]}


def undo(proposal_id: str, state_dir: Path | str) -> str:
    _check_id(proposal_id)
    state = Path(state_dir)
    journal_path = state / f"journal-{proposal_id}.json"
    journal = json.loads(journal_path.read_text(encoding="utf-8"))
    if journal.get("state") != "applied":
        raise EditError("Journal is not in applied state")
    expected_backup = state / "backups" / f"{proposal_id}.bak"
    if Path(journal.get("backup", "")).resolve() != expected_backup.resolve():
        raise EditError("Journal backup path does not match this proposal")
    destination = checked_file(journal["root"], journal["path"])
    current = destination.read_bytes()
    if digest(current) != journal["after_sha256"]:
        raise EditError("Current file changed since apply; refusing to overwrite it")
    backup = Path(journal["backup"])
    original = backup.read_bytes()
    if digest(original) != journal["before_sha256"]:
        raise EditError("Backup hash mismatch")
    fd, tmp_name = tempfile.mkstemp(prefix=".flock-undo-", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(original)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_name, destination)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    journal["state"] = "undone"
    journal["undone_at"] = time.time()
    journal_path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
    return "byte-for-byte undo completed"


def _approved_record(root: Path | str, project: str, proposal_id: str, approval: str, state: Path) -> tuple[dict[str, Any], Path, bytes, bytes]:
    _check_id(proposal_id)
    record_path = state / "proposals" / f"{proposal_id}.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    expected = record.pop("approval")
    actual = hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    record["approval"] = expected
    if project != record["project"] or str(Path(root).resolve(strict=True)) != record["root"] or approval != expected or actual != expected:
        raise EditError("Approval does not match this project, destination, proposal, or stored digest")
    path = checked_file(root, record["path"])
    original = path.read_bytes()
    if digest(original) != record["base_sha256"]:
        raise EditError(f"Original changed after proposal: {record['path']}")
    after = record["staged"].encode("utf-8")
    if digest(after) != record["new_sha256"]:
        raise EditError(f"Staged content hash mismatch: {record['path']}")
    return record, path, original, after


def apply_bundle(root: Path | str, project: str, approvals: list[dict[str, str]], state_dir: Path | str) -> dict[str, Any]:
    """Apply two or more separately approved file patches under one recoverable journal."""
    if len(approvals) < 2:
        raise EditError("Bundle apply requires at least two approved proposals")
    state = Path(state_dir)
    entries = []
    seen: set[str] = set()
    for item in approvals:
        if set(item) != {"proposal_id", "approval"} or not all(isinstance(v, str) for v in item.values()):
            raise EditError("Each bundle approval must contain proposal_id and approval strings")
        record, path, original, after = _approved_record(root, project, item["proposal_id"], item["approval"], state)
        if record["path"] in seen:
            raise EditError("A bundle cannot contain two changes to the same path; rebase them into one proposal")
        seen.add(record["path"])
        entries.append({"proposal_id": item["proposal_id"], "path": record["path"], "destination": str(path), "before_sha256": digest(original), "after_sha256": digest(after), "backup": "", "content": record["staged"]})
    bundle_id = uuid.uuid4().hex
    backup_dir = state / "backups" / bundle_id
    backup_dir.mkdir(parents=True, exist_ok=False)
    bundle_dir = state / "bundles"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    journal_path = bundle_dir / f"{bundle_id}.json"
    staged_files: list[tuple[Path, str]] = []
    for index, entry in enumerate(entries):
        destination = Path(entry["destination"])
        backup = backup_dir / f"{index}.bak"
        original = destination.read_bytes()
        if digest(original) != entry["before_sha256"]:
            raise EditError(f"Original changed while preparing bundle: {entry['path']}")
        backup.write_bytes(original)
        entry["backup"] = str(backup)
        fd, temp_name = tempfile.mkstemp(prefix=".flock-bundle-", dir=destination.parent)
        with os.fdopen(fd, "wb") as stream:
            stream.write(entry["content"].encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        staged_files.append((destination, temp_name))
    journal = {"bundle_id": bundle_id, "root": str(Path(root).resolve(strict=True)), "project": project, "state": "prepared", "entries": [{k: v for k, v in e.items() if k != "content"} for e in entries], "time": time.time()}
    journal_path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
    replaced: list[dict[str, Any]] = []
    try:
        for entry in entries:
            path = checked_file(root, entry["path"])
            if digest(path.read_bytes()) != entry["before_sha256"]:
                raise EditError(f"Original changed immediately before bundle apply: {entry['path']}")
        for (destination, temp_name), entry in zip(staged_files, entries):
            os.replace(temp_name, destination)
            replaced.append(entry)
        journal["state"] = "applied"
        journal_path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
    except BaseException:
        rollback_ok = True
        for entry in reversed(replaced):
            path = Path(entry["destination"])
            if digest(path.read_bytes()) != entry["after_sha256"]:
                rollback_ok = False
                continue
            _restore_backup(Path(entry["backup"]), path)
        journal["state"] = "rolled_back" if rollback_ok else "recovery_needed"
        journal_path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
        raise
    finally:
        for _, temp_name in staged_files:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
    return {"bundle_id": bundle_id, "state": "applied", "files": [{"path": e["path"], "before_sha256": e["before_sha256"], "after_sha256": e["after_sha256"]} for e in entries]}


def _restore_backup(backup: Path, destination: Path) -> None:
    content = backup.read_bytes()
    fd, tmp_name = tempfile.mkstemp(prefix=".flock-restore-", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, destination)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def undo_bundle(bundle_id: str, state_dir: Path | str) -> str:
    _check_id(bundle_id)
    state = Path(state_dir)
    journal_path = state / "bundles" / f"{bundle_id}.json"
    journal = json.loads(journal_path.read_text(encoding="utf-8"))
    if journal.get("state") != "applied":
        raise EditError("Bundle is not in applied state")
    for entry in journal["entries"]:
        path = checked_file(journal["root"], entry["path"])
        if digest(path.read_bytes()) != entry["after_sha256"]:
            raise EditError(f"File changed since bundle apply; refusing bundle undo: {entry['path']}")
        if digest(Path(entry["backup"]).read_bytes()) != entry["before_sha256"]:
            raise EditError(f"Bundle backup hash mismatch: {entry['path']}")
    journal["state"] = "undo_prepared"
    journal_path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
    for entry in reversed(journal["entries"]):
        _restore_backup(Path(entry["backup"]), Path(entry["destination"]))
    journal["state"] = "undone"
    journal["undone_at"] = time.time()
    journal_path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
    return "bundle undo completed"


def _check_id(proposal_id: str) -> None:
    if not re.fullmatch(r"[a-f0-9]{32}", proposal_id):
        raise EditError("Invalid proposal identifier")


def recover(state_dir: Path | str) -> list[str]:
    """Reconcile an interrupted apply without overwriting an unknown version."""
    state = Path(state_dir)
    outcomes: list[str] = []
    for journal_path in sorted(state.glob("journal-*.json")):
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        if journal.get("state") != "prepared":
            continue
        _check_id(journal.get("proposal_id", ""))
        file_path = checked_file(journal["root"], journal["path"])
        current = digest(file_path.read_bytes())
        if current == journal["after_sha256"]:
            journal["state"] = "applied"
            outcome = "finished apply journal"
        elif current == journal["before_sha256"]:
            journal["state"] = "not_applied"
            outcome = "confirmed apply did not modify original"
        else:
            outcomes.append(f"{journal['proposal_id']}: current file differs from both recorded hashes; manual recovery needed")
            continue
        journal_path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
        outcomes.append(f"{journal['proposal_id']}: {outcome}")
    bundle_dir = state / "bundles"
    if bundle_dir.exists():
        for journal_path in sorted(bundle_dir.glob("*.json")):
            journal = json.loads(journal_path.read_text(encoding="utf-8"))
            if journal.get("state") not in {"prepared", "undo_prepared"}:
                continue
            _check_id(journal.get("bundle_id", ""))
            current_states: list[str] = []
            invalid = False
            for entry in journal.get("entries", []):
                path = checked_file(journal["root"], entry["path"])
                current_hash = digest(path.read_bytes())
                backup = Path(entry["backup"])
                expected_backup = state / "backups" / journal["bundle_id"] / backup.name
                if backup.resolve() != expected_backup.resolve() or digest(backup.read_bytes()) != entry["before_sha256"]:
                    invalid = True
                    break
                if current_hash == entry["before_sha256"]:
                    current_states.append("before")
                elif current_hash == entry["after_sha256"]:
                    current_states.append("after")
                else:
                    invalid = True
                    break
            if invalid:
                outcomes.append(f"{journal['bundle_id']}: unknown file or backup hash; manual recovery needed")
                continue
            if journal["state"] == "prepared":
                if all(s == "after" for s in current_states):
                    journal["state"] = "applied"
                    outcome = "finished multi-file apply journal"
                else:
                    for entry, current_state in zip(journal["entries"], current_states):
                        if current_state == "after":
                            _restore_backup(Path(entry["backup"]), Path(entry["destination"]))
                    journal["state"] = "rolled_back" if any(s == "after" for s in current_states) else "not_applied"
                    outcome = "rolled back interrupted multi-file apply" if any(s == "after" for s in current_states) else "confirmed multi-file apply did not start"
            else:
                for entry, current_state in zip(journal["entries"], current_states):
                    if current_state == "after":
                        _restore_backup(Path(entry["backup"]), Path(entry["destination"]))
                journal["state"] = "undone"
                journal["undone_at"] = time.time()
                outcome = "finished interrupted multi-file undo"
            journal_path.write_text(json.dumps(journal, indent=2), encoding="utf-8")
            outcomes.append(f"{journal['bundle_id']}: {outcome}")
    return outcomes
