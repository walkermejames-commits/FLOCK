"""Consistent SQLite backup, verification and digest-confirmed restore."""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import secrets
import sqlite3
import time


class BackupError(ValueError):
    pass


def _local(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    if os.name == "nt" and str(resolved).startswith("\\\\"):
        raise BackupError("Network/UNC database paths are not supported")
    return resolved


def digest(path: Path | str) -> str:
    target = _local(Path(path))
    hasher = hashlib.sha256()
    with target.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def verify(path: Path | str) -> dict[str, object]:
    target = _local(Path(path))
    try:
        con = sqlite3.connect(f"file:{target.as_posix()}?mode=ro", uri=True, timeout=5)
        try:
            integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            con.close()
    except sqlite3.Error as exc:
        raise BackupError(f"SQLite backup cannot be opened: {exc}") from exc
    if integrity != "ok" or "jobs" not in tables:
        raise BackupError("Database integrity/schema check failed; expected jobs table")
    return {"path": str(target), "sha256": digest(target), "integrity": integrity, "tables": sorted(tables)}


def create(source: Path | str, destination: Path | str) -> dict[str, object]:
    src, dst = _local(Path(source)), _local(Path(destination))
    if src == dst or not src.is_file() or dst.exists():
        raise BackupError("Source must exist and backup destination must be new and different")
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        source_db = sqlite3.connect(src, timeout=5)
        backup_db = sqlite3.connect(dst, timeout=5)
        try:
            source_db.execute("PRAGMA busy_timeout=5000")
            source_db.backup(backup_db, pages=128, sleep=0.05)
        finally:
            backup_db.close()
            source_db.close()
        if os.name != "nt":
            os.chmod(dst, 0o600)
        return verify(dst)
    except (sqlite3.Error, BackupError) as exc:
        dst.unlink(missing_ok=True)
        if isinstance(exc, BackupError):
            raise
        raise BackupError(f"Consistent SQLite backup failed: {exc}") from exc


def restore(backup_path: Path | str, target_path: Path | str, *, confirm_sha256: str) -> dict[str, object]:
    src, target = _local(Path(backup_path)), _local(Path(target_path))
    if src == target:
        raise BackupError("Backup and restore target must differ")
    checked = verify(src)
    if not isinstance(confirm_sha256, str) or not secrets.compare_digest(checked["sha256"], confirm_sha256.lower()):
        raise BackupError("Restore digest confirmation does not match this backup")
    if not target.is_file():
        raise BackupError("Restore target database does not exist")
    pre = target.with_name(f"{target.name}.pre-restore-{int(time.time())}-{secrets.token_hex(3)}.sqlite3")
    before = create(target, pre)
    try:
        source_db = sqlite3.connect(src, timeout=5)
        target_db = sqlite3.connect(target, timeout=5)
        try:
            target_db.execute("PRAGMA busy_timeout=5000")
            source_db.backup(target_db, pages=128, sleep=0.05)
        finally:
            target_db.close()
            source_db.close()
        after = verify(target)
    except (sqlite3.Error, BackupError) as exc:
        try:
            rollback_db = sqlite3.connect(pre, timeout=5)
            target_db = sqlite3.connect(target, timeout=5)
            try:
                rollback_db.backup(target_db)
            finally:
                target_db.close()
                rollback_db.close()
        except sqlite3.Error as rollback_exc:
            raise BackupError(f"Restore failed ({exc}) and pre-restore rollback failed ({rollback_exc}); preserve {pre}") from rollback_exc
        raise BackupError(f"Restore failed; original database recovered from {pre}: {exc}") from exc
    return {"restored": str(target), "backup_sha256": checked["sha256"], "pre_restore_backup": before["path"], "pre_restore_sha256": before["sha256"], "integrity": after["integrity"]}
