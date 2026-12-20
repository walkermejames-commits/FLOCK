"""SQLite persistence for recoverable, local Flock jobs."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

STATES = {"queued", "running", "verifying", "done", "waiting_for_model", "waiting_for_approval", "paused", "failed", "cancelled"}


def default_data_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        return Path(base) / "Flock" if base else Path.home() / "AppData" / "Local" / "Flock"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "flock"


def connect(path: Path | str) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=5000")
    if str(path) != ":memory:":
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        if os.name != "nt":
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
    migrate(db)
    return db


def migrate(db: sqlite3.Connection) -> None:
    db.executescript("""
    CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied_at REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS jobs(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      project TEXT NOT NULL CHECK(length(project) BETWEEN 1 AND 120),
      goal TEXT NOT NULL CHECK(length(goal) BETWEEN 1 AND 10000),
      policy_snapshot TEXT NOT NULL,
      state TEXT NOT NULL CHECK(state IN ('queued','running','verifying','done','waiting_for_model','waiting_for_approval','paused','failed','cancelled')),
      revision INTEGER NOT NULL DEFAULT 0 CHECK(revision >= 0),
      created_at REAL NOT NULL,
      reason TEXT,
      next_action TEXT,
      model TEXT NOT NULL,
      result TEXT,
      route TEXT NOT NULL DEFAULT 'ollama_unverified' CHECK(route IN ('ollama_unverified','simulated')),
adapter_key TEXT NOT NULL DEFAULT 'tower_admitted',
      retry_after REAL
    );
    CREATE TABLE IF NOT EXISTS steps(
      job INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
      ordinal INTEGER NOT NULL CHECK(ordinal >= 0),
      input_hash TEXT NOT NULL,
      status TEXT NOT NULL CHECK(status IN ('queued','running','done','failed','cancelled')),
      lease_until REAL,
      attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts >= 0),
      result_ref TEXT,
      fence TEXT,
      PRIMARY KEY(job, ordinal)
    );
    CREATE TABLE IF NOT EXISTS events(
      job INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
      sequence INTEGER NOT NULL CHECK(sequence > 0),
      kind TEXT NOT NULL,
      safe_summary TEXT NOT NULL,
      time REAL NOT NULL,
      PRIMARY KEY(job, sequence)
    );
    CREATE TABLE IF NOT EXISTS artifacts(
      hash TEXT PRIMARY KEY CHECK(length(hash)=64),
      size INTEGER NOT NULL CHECK(size >= 0),
      project TEXT NOT NULL,
      location TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS jobs_project_created ON jobs(project, created_at DESC);
    CREATE INDEX IF NOT EXISTS jobs_state ON jobs(state);
    CREATE TABLE IF NOT EXISTS finish_preferences(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),
      pinned_project TEXT,
      dismissed_project TEXT,
      updated_at REAL NOT NULL
    );
    """)
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES(1, ?)", (time.time(),))
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES(2, ?)", (time.time(),))
    columns = {row[1] for row in db.execute("PRAGMA table_info(jobs)")}
    if "adapter_key" not in columns:
        db.execute("ALTER TABLE jobs ADD COLUMN adapter_key TEXT NOT NULL DEFAULT 'tower_admitted'")
    db.execute("INSERT OR IGNORE INTO schema_migrations VALUES(3, ?)", (time.time(),))


def event(db: sqlite3.Connection, job: int, kind: str, summary: str, now: float | None = None) -> None:
    seq = db.execute("SELECT COALESCE(MAX(sequence),0)+1 FROM events WHERE job=?", (job,)).fetchone()[0]
    db.execute("INSERT INTO events VALUES(?,?,?,?,?)", (job, seq, kind, summary[:300], now or time.time()))


def create_job(db: sqlite3.Connection, project: str, goal: str, model: str, simulated: bool = False, policy: dict[str, object] | None = None, adapter_key: str = "tower_admitted") -> int:
    if not project.strip() or len(project) > 120:
        raise ValueError("Project must be 1-120 characters")
    if not goal.strip() or len(goal) > 10000:
        raise ValueError("Goal must be 1–10000 characters")
    if not model.strip() or len(model) > 200:
        raise ValueError("Choose an exact installed model name")
    route = "simulated" if simulated else "ollama_unverified"
    if adapter_key not in {"tower_admitted", "test_fixture_http", "simulated", "desk_cpu_validation"}:
        raise ValueError("Unsupported local model adapter")
    snapshot = {"destination": "this computer", "change_mode": "read_only", "spend_limit": 0, "runtime_locality": "simulated" if simulated else "unverified", "sensitivity": "ordinary"}
    snapshot.update(policy or {})
    with transaction(db):
        cur = db.execute("INSERT INTO jobs(project,goal,policy_snapshot,state,revision,created_at,model,route,adapter_key) VALUES(?,?,?,'queued',0,?,?,?,?)", (project, goal, json.dumps(snapshot), time.time(), model, route, "simulated" if simulated else adapter_key))
        job = int(cur.lastrowid)
        digest = hashlib.sha256((goal + "\0" + model).encode("utf-8")).hexdigest()
        db.execute("INSERT INTO steps(job,ordinal,input_hash,status) VALUES(?,0,?,'queued')", (job, digest))
        event(db, job, "queued", "Job queued; no model call has been made")
    return job


@contextmanager
def transaction(db: sqlite3.Connection) -> Iterator[None]:
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        # SQLITE_FULL and some I/O failures may have already rolled back the
        # active transaction. Do not mask the original storage error.
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
