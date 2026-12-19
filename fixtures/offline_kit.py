"""Build and verify a source-only FLOCK offline handoff bundle.

The bundle contains the app source and local documentation, never a runtime,
model, database, credential, user profile, test data, or installation payload.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath
from typing import Iterable

ROOT_FILES = ("FLOCK.md", "README.md", "DEPENDENCIES.md", "START.txt", "Start-Flock.ps1")
REQUIRED_FILES = (*ROOT_FILES, "flock_app/__init__.py", "flock_app/__main__.py", "flock_app/cli.py")
ALLOWED_SUFFIXES = {".py", ".md", ".txt", ".ps1", ".html", ".css", ".js", ".json", ".toml"}
FORBIDDEN_SUFFIXES = {".gguf", ".safetensors", ".sqlite", ".sqlite3", ".db", ".onnx", ".pt", ".pth", ".pem", ".p12", ".key"}
MANIFEST_NAME = "bundle-manifest.json"
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_BUNDLE_BYTES = 20 * 1024 * 1024


class KitError(ValueError):
    pass


def _safe_name(name: str) -> bool:
    path = PurePosixPath(name)
    return not path.is_absolute() and bool(path.parts) and all(part not in {"", ".", ".."} for part in path.parts) and "\\" not in name


def _digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _source_files(source: Path) -> list[tuple[str, Path]]:
    root = source.resolve(strict=True)
    if not root.is_dir():
        raise KitError("Source root must be an existing directory")
    candidates: list[tuple[str, Path]] = []
    for name in ROOT_FILES:
        path = root / name
        if not path.is_file() or path.is_symlink():
            raise KitError(f"Required source file is missing or not regular: {name}")
        candidates.append((name, path))
    app = root / "flock_app"
    if not app.is_dir() or app.is_symlink():
        raise KitError("flock_app must be a regular source directory")
    for path in sorted(app.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if "__pycache__" in path.relative_to(root).parts:
            continue
        if path.is_symlink():
            raise KitError(f"Symlinks are not allowed in the app bundle: {relative}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise KitError(f"Non-regular source file is not allowed: {relative}")
        if path.suffix.lower() in FORBIDDEN_SUFFIXES or path.suffix.lower() not in ALLOWED_SUFFIXES:
            raise KitError(f"Unsupported or runtime/data file is not allowed in the app bundle: {relative}")
        candidates.append((relative, path))
    names = {name for name, _ in candidates}
    missing = sorted(set(REQUIRED_FILES) - names)
    if missing:
        raise KitError("Required package entries missing: " + ", ".join(missing))
    total = 0
    for name, path in candidates:
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            raise KitError(f"Source file exceeds the 2 MiB limit: {name}")
        total += size
    if total > MAX_BUNDLE_BYTES:
        raise KitError("Source bundle exceeds the 20 MiB limit")
    return sorted(candidates)


def build_bundle(source: Path | str, output: Path | str) -> dict[str, object]:
    root = Path(source).resolve(strict=True)
    destination = Path(output).resolve()
    if destination == root or root in destination.parents:
        raise KitError("Bundle output must be outside the source tree")
    files = _source_files(root)
    entries: list[dict[str, object]] = []
    payloads: list[tuple[str, bytes]] = []
    for name, path in files:
        if not _safe_name(name):
            raise KitError(f"Unsafe source path: {name}")
        payload = path.read_bytes()
        payloads.append((name, payload))
        entries.append({"path": name, "size": len(payload), "sha256": _digest(payload)})
    manifest = {
        "schema_version": 1,
        "bundle_type": "flock-source-only",
        "source_only": True,
        "runtime_or_model_included": False,
        "credential_scan": "not performed; review required before sharing",
        "user_data_included": False,
        "external_python_dependencies": [],
        "requires": "Python 3.11+; user-supplied runtime/model are separate and not included",
        "files": entries,
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, payload in payloads:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, payload)
        info = zipfile.ZipInfo(MANIFEST_NAME, date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = (stat.S_IFREG | 0o644) << 16
        archive.writestr(info, json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return verify_bundle(destination)


def verify_bundle(bundle: Path | str) -> dict[str, object]:
    path = Path(bundle)
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            names = [item.filename for item in infos]
            if len(names) != len(set(names)):
                raise KitError("Bundle contains duplicate paths")
            if MANIFEST_NAME not in names:
                raise KitError("Bundle manifest is missing")
            for info in infos:
                name = info.filename
                if not _safe_name(name) or "__pycache__" in PurePosixPath(name).parts:
                    raise KitError(f"Unsafe bundle path: {name}")
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode) or (mode and not stat.S_ISREG(mode)):
                    raise KitError(f"Non-regular bundle entry: {name}")
                if name != MANIFEST_NAME:
                    suffix = PurePosixPath(name).suffix.lower()
                    if suffix not in ALLOWED_SUFFIXES or suffix in FORBIDDEN_SUFFIXES:
                        raise KitError(f"Forbidden bundle entry: {name}")
            manifest = json.loads(archive.read(MANIFEST_NAME))
            if manifest.get("schema_version") != 1 or manifest.get("bundle_type") != "flock-source-only":
                raise KitError("Unsupported source bundle manifest")
            if manifest.get("source_only") is not True or manifest.get("runtime_or_model_included") is not False or manifest.get("user_data_included") is not False:
                raise KitError("Bundle manifest violates source-only policy")
            expected = manifest.get("files")
            if not isinstance(expected, list):
                raise KitError("Bundle manifest file list is invalid")
            expected_names: set[str] = set()
            for item in expected:
                if not isinstance(item, dict) or set(item) != {"path", "size", "sha256"}:
                    raise KitError("Bundle manifest entry is malformed")
                name = item["path"]
                if not isinstance(name, str) or not _safe_name(name) or name == MANIFEST_NAME or name in expected_names:
                    raise KitError("Bundle manifest contains an unsafe or duplicate path")
                if not isinstance(item["size"], int) or not isinstance(item["sha256"], str) or len(item["sha256"]) != 64:
                    raise KitError("Bundle manifest size or digest is invalid")
                expected_names.add(name)
                payload = archive.read(name)
                if len(payload) != item["size"] or _digest(payload) != item["sha256"]:
                    raise KitError(f"Bundle content digest mismatch: {name}")
            actual = set(names) - {MANIFEST_NAME}
            if actual != expected_names:
                raise KitError("Bundle entries do not match its manifest")
            missing = set(REQUIRED_FILES) - actual
            if missing:
                raise KitError("Required bundle entries missing: " + ", ".join(sorted(missing)))
            return {"valid": True, "path": str(path.resolve()), "file_count": len(actual), "bytes": path.stat().st_size, "source_only": True, "runtime_or_model_included": False}
    except (OSError, zipfile.BadZipFile, json.JSONDecodeError, KeyError, TypeError) as exc:
        if isinstance(exc, KitError):
            raise
        raise KitError(f"Cannot verify source bundle: {type(exc).__name__}") from exc


def preflight_extracted_bundle(
    bundle: Path | str,
    extracted: Path | str,
    *,
    runtime_version: tuple[int, int, int] | None = None,
    timeout_seconds: float = 10.0,
) -> dict[str, object]:
    """Check a source ZIP and its extraction, then run only CLI help.

    No model/runtime discovery, HTTP listener, install, or generation occurs.
    Paths are deliberately omitted from the returned report.
    """
    artifact = Path(bundle)
    extracted_root = Path(extracted)
    version = runtime_version or sys.version_info[:3]
    checks: list[dict[str, str]] = []

    if not artifact.is_file():
        checks.append({"name": "source bundle", "status": "blocked", "detail": "Required source ZIP is missing; select the portable FLOCK bundle."})
        checks.append({"name": "Python", "status": "pass" if version >= (3, 11, 0) else "blocked", "detail": f"Python {version[0]}.{version[1]}.{version[2]}"})
        checks.append({"name": "extracted startup/CLI", "status": "not_run", "detail": "Extracted files were not checked because the bundle is missing."})
        return _preflight_report(checks)

    try:
        verified = verify_bundle(artifact)
        with zipfile.ZipFile(artifact) as archive:
            manifest = json.loads(archive.read(MANIFEST_NAME))
            expected = {item["path"]: item for item in manifest["files"]}
            expected[MANIFEST_NAME] = {"size": len(archive.read(MANIFEST_NAME)), "sha256": _digest(archive.read(MANIFEST_NAME))}
        checks.append({"name": "source bundle", "status": "pass", "detail": f"Verified source-only ZIP ({verified['file_count']} files; no model/runtime)."})
    except (KitError, OSError, zipfile.BadZipFile, json.JSONDecodeError, KeyError, TypeError):
        checks.append({"name": "source bundle", "status": "blocked", "detail": "Artifact is unreadable or failed source-only integrity checks."})
        expected = {}

    py_ok = version >= (3, 11, 0)
    checks.append({"name": "Python", "status": "pass" if py_ok else "blocked", "detail": f"Python {version[0]}.{version[1]}.{version[2]}" + (" meets 3.11+." if py_ok else " is below required 3.11+; use a supported Python installation." )})

    inventory_ok = bool(expected)
    launcher_ok = False
    cli_ok = False
    if not extracted_root.is_dir():
        checks.append({"name": "extracted files", "status": "blocked", "detail": "Extraction directory is missing; extract the verified ZIP to a new empty folder."})
        checks.append({"name": "launcher contract", "status": "not_run", "detail": "Start-Flock.ps1 could not be inspected."})
        checks.append({"name": "CLI help", "status": "not_run", "detail": "CLI was not started because extraction is missing."})
    elif not expected:
        checks.append({"name": "extracted files", "status": "blocked", "detail": "Cannot compare extracted files to a valid source bundle."})
        checks.append({"name": "launcher contract", "status": "not_run", "detail": "Launcher was not inspected."})
        checks.append({"name": "CLI help", "status": "not_run", "detail": "CLI was not started because bundle validation failed."})
    else:
        actual: dict[str, Path] = {}
        unsafe = False
        for item in extracted_root.rglob("*"):
            if item.is_symlink() or bool(getattr(item, "is_junction", lambda: False)()):
                unsafe = True
                continue
            if item.is_file():
                relative = item.relative_to(extracted_root).as_posix()
                actual[relative] = item
        missing = sorted(set(expected) - set(actual))
        extra = set(actual) - set(expected)
        mismatch = False
        for name in set(expected) & set(actual):
            path = actual[name]
            if path.stat().st_size != expected[name]["size"] or _digest(path.read_bytes()) != expected[name]["sha256"]:
                mismatch = True
                break
        inventory_ok = not (unsafe or missing or extra or mismatch)
        if inventory_ok:
            checks.append({"name": "extracted files", "status": "pass", "detail": f"All {len(expected)} extracted entries match the verified archive."})
        else:
            reasons = []
            if missing:
                reasons.append(f"missing {len(missing)} packaged file(s), including {missing[0]}")
            if extra:
                reasons.append(f"found {len(extra)} unexpected file(s); extract to a new empty folder")
            if unsafe:
                reasons.append("found a symlink")
            if mismatch:
                reasons.append("a file differs from its archive digest")
            checks.append({"name": "extracted files", "status": "blocked", "detail": "; ".join(reasons) + "."})

        launcher = actual.get("Start-Flock.ps1")
        if inventory_ok and launcher is not None:
            try:
                launcher_text = launcher.read_text(encoding="utf-8")
                launcher_ok = "Python 3.11+" in launcher_text and "py -3 -m flock_app desk --port $Port" in launcher_text
            except (OSError, UnicodeDecodeError):
                launcher_ok = False
        checks.append({"name": "launcher contract", "status": "pass" if launcher_ok else ("blocked" if inventory_ok else "not_run"), "detail": "Windows launcher has the Python version gate and expected Desk command." if launcher_ok else ("Launcher is missing, unreadable, or does not match the expected Python 3.11+ Desk command." if inventory_ok else "Launcher was not checked because extracted files failed verification.")})

        required_cli = {"flock_app/__init__.py", "flock_app/__main__.py", "flock_app/cli.py"}
        if inventory_ok and launcher_ok and required_cli.issubset(actual) and py_ok:
            safe_env = {key: value for key, value in os.environ.items() if key in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP"}}
            safe_env["PYTHONDONTWRITEBYTECODE"] = "1"
            try:
                result = subprocess.run(
                    [sys.executable, "-B", "-S", "-m", "flock_app", "--help"],
                    cwd=extracted_root,
                    env=safe_env,
                    capture_output=True,
                    timeout=timeout_seconds,
                    check=False,
                )
                cli_ok = result.returncode == 0 and b"usage:" in result.stdout.lower()
                detail = "Extracted CLI help exited successfully; no listener or model command was started." if cli_ok else f"Extracted CLI help exited with code {result.returncode}; check the package's Python entrypoint. Output was withheld."
            except subprocess.TimeoutExpired:
                detail = f"Extracted CLI help exceeded {timeout_seconds:g} seconds; stop and inspect the staged package."
            except OSError as exc:
                detail = f"Could not start extracted CLI ({type(exc).__name__}); check the Python executable and extracted package."
            checks.append({"name": "CLI help", "status": "pass" if cli_ok else "blocked", "detail": detail})
        else:
            reason = "CLI help was not run because the bundle, extraction, launcher, or Python prerequisite failed."
            checks.append({"name": "CLI help", "status": "not_run", "detail": reason})

    checks.append({"name": "model/runtime", "status": "not_checked", "detail": "No runtime discovery, model call, inference, or listener is part of this preflight."})
    return _preflight_report(checks)


def _preflight_report(checks: list[dict[str, str]]) -> dict[str, object]:
    passed = all(item["status"] in {"pass", "not_checked"} for item in checks)
    return {
        "status": "READY_FOR_CLI_ONLY" if passed else "BLOCKED",
        "artifact": "portable FLOCK source ZIP",
        "checks": checks,
        "model_calls": 0,
        "next_action": "Use the package only for CLI startup review; model/runtime and offline readiness are separate gates." if passed else "Resolve the blocked check(s) above, then rerun this preflight.",
    }


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build or verify a source-only offline FLOCK bundle")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    build.add_argument("--source", type=Path, default=Path.cwd())
    build.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("bundle", type=Path)
    preflight = sub.add_parser("preflight", help="Check a bundle and extracted CLI without model calls")
    preflight.add_argument("bundle", type=Path)
    preflight.add_argument("--extracted", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            result = build_bundle(args.source, args.output)
        elif args.command == "verify":
            result = verify_bundle(args.bundle)
        else:
            result = preflight_extracted_bundle(args.bundle, args.extracted)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("status", "READY") != "BLOCKED" else 2
    except KitError as exc:
        print(f"Offline kit blocked: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
