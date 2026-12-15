"""Opt-in, local replay experiments. This module never calls a model by itself."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
import secrets
import sqlite3
import time
from typing import Callable

SECRET_PATTERN = re.compile(r"(?i)(?:sk-[A-Za-z0-9_-]{16,}|xai-[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z_-]{24,}|-----BEGIN (?:RSA |OPENSSH )?PRIVATE KEY-----)")


class ReplayError(ValueError):
    pass


@dataclass(frozen=True)
class Measurement:
    output: str
    tool_calls: int = 0
    latency_ms: int = 0
    peak_memory_bytes: int | None = None
    failed_attempts: int = 0


@dataclass(frozen=True)
class Case:
    case_id: str
    task_type: str
    input_text: str
    expected_output: str
    opted_in: bool
    visibility: str = "ordinary"
    private: bool = False
    held_out: bool = False


def ensure_schema(con: sqlite3.Connection) -> None:
    con.executescript("""
    CREATE TABLE IF NOT EXISTS replay_cases(
      case_id TEXT PRIMARY KEY, task_type TEXT NOT NULL, input_text TEXT NOT NULL,
      expected_output TEXT NOT NULL, visibility TEXT NOT NULL CHECK(visibility='ordinary'),
      opted_in INTEGER NOT NULL CHECK(opted_in=1), held_out INTEGER NOT NULL CHECK(held_out IN (0,1)),
      created_at REAL NOT NULL
    );
    CREATE TABLE IF NOT EXISTS replay_runs(
      run_id TEXT PRIMARY KEY, label TEXT NOT NULL, created_at REAL NOT NULL,
      state TEXT NOT NULL CHECK(state IN ('measured','adopted','rolled_back')),
      baseline_label TEXT NOT NULL, approved INTEGER NOT NULL DEFAULT 0 CHECK(approved IN (0,1))
    );
    CREATE TABLE IF NOT EXISTS replay_results(
      run_id TEXT NOT NULL REFERENCES replay_runs(run_id) ON DELETE CASCADE,
      case_id TEXT NOT NULL REFERENCES replay_cases(case_id) ON DELETE CASCADE,
      arm TEXT NOT NULL CHECK(arm IN ('baseline','candidate')),
      quality REAL NOT NULL CHECK(quality BETWEEN 0 AND 1),
      tool_calls INTEGER NOT NULL CHECK(tool_calls>=0), latency_ms INTEGER NOT NULL CHECK(latency_ms>=0),
      peak_memory_bytes INTEGER, failed_attempts INTEGER NOT NULL CHECK(failed_attempts>=0),
      output_hash TEXT NOT NULL CHECK(length(output_hash)=64),
      PRIMARY KEY(run_id,case_id,arm)
    );
    CREATE TABLE IF NOT EXISTS replay_model_metadata(
      run_id TEXT PRIMARY KEY REFERENCES replay_runs(run_id) ON DELETE CASCADE,
      metadata_json TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS replay_active(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1), label TEXT NOT NULL,
      previous_label TEXT, run_id TEXT REFERENCES replay_runs(run_id)
    );
    INSERT OR IGNORE INTO replay_active(singleton,label) VALUES(1,'baseline');
    """)
    con.execute("INSERT OR IGNORE INTO schema_migrations(version,applied_at) VALUES(4,?)", (time.time(),))


def add_case(con: sqlite3.Connection, case: Case, *, now: float | None = None) -> None:
    if case.private or case.visibility != "ordinary":
        raise ReplayError("Private and non-ordinary sessions cannot enter replay")
    if not case.opted_in:
        raise ReplayError("Replay capture requires explicit opt-in")
    if not case.task_type.strip() or len(case.task_type) > 80 or not case.input_text.strip() or len(case.input_text) > 20_000 or len(case.expected_output) > 20_000:
        raise ReplayError("Replay case fields are empty or exceed the 20 KB bound")
    if SECRET_PATTERN.search(case.input_text + "\n" + case.expected_output):
        raise ReplayError("Credential-like text must be removed before replay capture")
    ensure_schema(con)
    try:
        con.execute("INSERT INTO replay_cases VALUES(?,?,?,?,?,?,?,?)", (case.case_id, case.task_type, case.input_text, case.expected_output, "ordinary", 1, int(case.held_out), now or time.time()))
    except sqlite3.IntegrityError as exc:
        raise ReplayError("Replay case id already exists or is invalid") from exc


def _compare(con: sqlite3.Connection, label: str, baseline_label: str,
            baseline: Callable[[str], Measurement], candidate: Callable[[str], Measurement], *,
            now: float | None = None, counterbalance: bool = False) -> dict[str, object]:
    if not label.strip() or len(label) > 120 or not baseline_label.strip() or len(baseline_label) > 120:
        raise ReplayError("Experiment labels must be bounded text")
    cases = con.execute("SELECT * FROM replay_cases WHERE opted_in=1 AND visibility='ordinary' AND held_out=1 ORDER BY case_id").fetchall()
    if not cases:
        raise ReplayError("No opt-in held-out replay cases are available")
    run_id = secrets.token_hex(16)
    con.execute("INSERT INTO replay_runs(run_id,label,created_at,state,baseline_label) VALUES(?,?,?,'measured',?)", (run_id, label, now or time.time(), baseline_label))
    per_task: dict[str, dict[str, list[float]]] = {}
    peak_memory: dict[str, list[int]] = {"baseline": [], "candidate": []}
    total = {"baseline": {"quality": 0.0, "tool_calls": 0, "latency_ms": 0, "peak_memory_bytes": None, "failed_attempts": 0}, "candidate": {"quality": 0.0, "tool_calls": 0, "latency_ms": 0, "peak_memory_bytes": None, "failed_attempts": 0}}
    for case_index, case in enumerate(cases):
        task = per_task.setdefault(case["task_type"], {"baseline": [], "candidate": []})
        order = (("baseline", baseline), ("candidate", candidate))
        if counterbalance and case_index % 2:
            order = tuple(reversed(order))
        for arm, runner in order:
            measured = runner(case["input_text"])
            if not isinstance(measured, Measurement) or measured.tool_calls < 0 or measured.latency_ms < 0 or measured.failed_attempts < 0 or (measured.peak_memory_bytes is not None and measured.peak_memory_bytes < 0):
                raise ReplayError("Runner returned invalid measurements")
            if SECRET_PATTERN.search(measured.output):
                raise ReplayError("Credential-like output must be removed before replay scoring")
            quality = float(measured.output.strip() == case["expected_output"].strip())
            digest = hashlib.sha256(measured.output.encode("utf-8")).hexdigest()
            con.execute("INSERT INTO replay_results VALUES(?,?,?,?,?,?,?,?,?)", (run_id, case["case_id"], arm, quality, measured.tool_calls, measured.latency_ms, measured.peak_memory_bytes, measured.failed_attempts, digest))
            task[arm].append(quality)
            total[arm]["quality"] += quality
            total[arm]["tool_calls"] += measured.tool_calls
            total[arm]["latency_ms"] += measured.latency_ms
            total[arm]["failed_attempts"] += measured.failed_attempts
            if measured.peak_memory_bytes is not None:
                peak_memory[arm].append(measured.peak_memory_bytes)
    count = len(cases)
    for arm in total:
        total[arm]["quality"] /= count
        total[arm]["peak_memory_bytes"] = max(peak_memory[arm]) if peak_memory[arm] else None
    winner = total["candidate"]["quality"] > total["baseline"]["quality"] and all(sum(row["candidate"]) >= sum(row["baseline"]) for row in per_task.values())
    return {"run_id": run_id, "label": label, "baseline_label": baseline_label, "cases": count, "quality_metric": "strict exact match against the case's expected output; not a subjective quality score", "metrics": total, "per_task_quality": {kind: {arm: sum(scores)/len(scores) for arm, scores in arms.items()} for kind, arms in per_task.items()}, "candidate_wins": winner, "approved": False, "next_action": "Review held-out task results and approve explicitly if this candidate is a measured improvement"}


def compare(con: sqlite3.Connection, label: str, baseline_label: str,
            baseline: Callable[[str], Measurement], candidate: Callable[[str], Measurement], *,
            now: float | None = None, counterbalance: bool = False,
            model_metadata: dict[str, object] | None = None) -> dict[str, object]:
    ensure_schema(con)
    con.execute("SAVEPOINT flock_replay_measurement")
    try:
        report = _compare(con, label, baseline_label, baseline, candidate, now=now, counterbalance=counterbalance)
        if model_metadata is not None:
            if len(json.dumps(model_metadata, ensure_ascii=False)) > 4000:
                raise ReplayError("Model run metadata exceeds the 4 KB limit")
            con.execute("INSERT INTO replay_model_metadata(run_id,metadata_json) VALUES(?,?)", (report["run_id"], json.dumps(model_metadata, ensure_ascii=False, sort_keys=True)))
            report["model_metadata"] = model_metadata
        con.execute("RELEASE SAVEPOINT flock_replay_measurement")
        return report
    except Exception:
        con.execute("ROLLBACK TO SAVEPOINT flock_replay_measurement")
        con.execute("RELEASE SAVEPOINT flock_replay_measurement")
        raise


def adopt(con: sqlite3.Connection, run_id: str, *, approve: bool) -> str:
    ensure_schema(con)
    run = con.execute("SELECT * FROM replay_runs WHERE run_id=?", (run_id,)).fetchone()
    if run is None or not approve:
        raise ReplayError("Adoption requires an existing run and explicit approval")
    score = con.execute("SELECT arm,AVG(quality) q FROM replay_results WHERE run_id=? GROUP BY arm", (run_id,)).fetchall()
    values = {row["arm"]: row["q"] for row in score}
    if values.get("candidate", 0) <= values.get("baseline", 0):
        raise ReplayError("Candidate did not beat the baseline on held-out quality")
    task_scores = con.execute("SELECT c.task_type,r.arm,AVG(r.quality) q FROM replay_results r JOIN replay_cases c ON c.case_id=r.case_id WHERE r.run_id=? GROUP BY c.task_type,r.arm", (run_id,)).fetchall()
    by_task = {(row["task_type"], row["arm"]): row["q"] for row in task_scores}
    task_types = {key[0] for key in by_task}
    if any(by_task.get((kind, "candidate"), 0) < by_task.get((kind, "baseline"), 0) for kind in task_types):
        raise ReplayError("Candidate regresses at least one task type")
    active = con.execute("SELECT label FROM replay_active WHERE singleton=1").fetchone()[0]
    con.execute("UPDATE replay_active SET previous_label=?,label=?,run_id=? WHERE singleton=1", (active, run["label"], run_id))
    con.execute("UPDATE replay_runs SET state='adopted',approved=1 WHERE run_id=?", (run_id,))
    return run["label"]


def rollback(con: sqlite3.Connection) -> str:
    ensure_schema(con)
    row = con.execute("SELECT label,previous_label,run_id FROM replay_active WHERE singleton=1").fetchone()
    if not row["previous_label"]:
        raise ReplayError("No adopted candidate is available to roll back")
    con.execute("UPDATE replay_active SET label=?,previous_label=NULL,run_id=NULL WHERE singleton=1", (row["previous_label"],))
    if row["run_id"]:
        con.execute("UPDATE replay_runs SET state='rolled_back' WHERE run_id=?", (row["run_id"],))
    return row["previous_label"]
