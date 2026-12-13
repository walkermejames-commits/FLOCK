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


def propose(root: Path | str, project: str, raw_action: str, state_dir: Path | str) -> dict[str, str]:
    action = parse_action(raw_action)
    relative = action["arguments"]["path"]
    original, _ = read_file(root, relative)
    if digest(original) != action["arguments"]["base_sha256"]:
        raise EditError("Base hash is stale; inspect the file again")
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
    root_abs = str(Path(root).resolve(strict=True))
    record = {"id": uuid.uuid4().hex, "project": project, "root": root_abs, "path": relative, "base_sha256": digest(original), "new_sha256": digest(staged), "staged": staged_text, "created_at": time.time(), "step_id": action["step_id"], "expected_observation": action["expected_observation"]}
    approval = hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    record["approval"] = approval
    directory = Path(state_dir) / "proposals"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{record['id']}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    before = original.decode("utf-8").splitlines(keepends=True)
    after = staged.decode("utf-8").splitlines(keepends=True)
    return {"id": record["id"], "approval": approval, "diff": "".join(difflib.unified_diff(before, after, fromfile=relative, tofile=relative + " (staged)")), "verification": verification, "original_unchanged": "yes"}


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
    return outcomes
