"""Durable job lifecycle with atomic claims and fencing tokens."""

from __future__ import annotations

import sqlite3
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from . import admission, db as store
from .runner import Cancelled, ModelError, RateLimited, generate, list_models, simulated_answer

LEASE_SECONDS = 185


class JobBusy(Exception):
    pass


def _cancelled(path: Path | str, job_id: int) -> bool:
    con = sqlite3.connect(path, timeout=2)
    try:
        row = con.execute("SELECT state FROM jobs WHERE id=?", (job_id,)).fetchone()
        return not row or row[0] == "cancelled"
    finally:
        con.close()


def tower_admission() -> admission.TowerAdmissionAdapter:
    # Resolve module globals at call time so deterministic unit patches remain
    # injectable without adding an environment-selectable production backend.
    return admission.TowerAdmissionAdapter(lambda: list_models(), lambda *args, **kwargs: generate(*args, **kwargs))


def run_job(path: Path | str, job_id: int, clock: Callable[[], float] = time.time, *, model_adapter: admission.LocalModelAdmission | None = None) -> str | None:
    db = store.connect(path)
    fence = uuid.uuid4().hex
    now = clock()
    try:
        with store.transaction(db):
            job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if job is None:
                raise ValueError(f"Unknown job {job_id}")
            if job["state"] == "done":
                return job["result"]
            if job["state"] == "cancelled":
                raise Cancelled()
            step = db.execute("SELECT * FROM steps WHERE job=? AND ordinal=0", (job_id,)).fetchone()
            if step is None:
                raise RuntimeError("Job has no executable step")
            if job["state"] == "running" and step["lease_until"] and step["lease_until"] > now:
                raise JobBusy(f"Job {job_id} is already running until {step['lease_until']:.0f}")
            if job["state"] == "paused" and job["retry_after"] and job["retry_after"] > now:
                wait = int(job["retry_after"] - now)
                raise JobBusy(f"This route is paused for about {wait} more seconds after HTTP 429")
            old_revision = job["revision"]
            db.execute("UPDATE jobs SET state='running',revision=revision+1,reason=NULL,next_action=NULL,retry_after=NULL WHERE id=? AND revision=?", (job_id, old_revision))
            db.execute("UPDATE steps SET status='running',lease_until=?,attempts=attempts+1,fence=? WHERE job=? AND ordinal=0", (now + LEASE_SECONDS, fence, job_id))
            route = job["route"]
            adapter_key = job["adapter_key"]
            summary = "Deterministic fixture started; no model call" if route == "simulated" else "Model request started; local runtime upstream is unverified"
            store.event(db, job_id, "running", summary)
            running_revision = old_revision + 1
            goal, model = job["goal"], job["model"]
    finally:
        db.close()

    def is_cancelled() -> bool:
        return _cancelled(path, job_id)

    try:
        if route == "simulated":
            answer = simulated_answer(goal)
        else:
            adapter = model_adapter or tower_admission()
            admission.validate_adapter(adapter)
            if adapter.adapter_key != adapter_key:
                raise ModelError(f"This job is bound to adapter {adapter_key!r}; selected adapter {adapter.adapter_key!r} is not allowed. No route switch was attempted.")
            answer = adapter.generate(goal, model, is_cancelled, idempotency_key=f"flock-job-{job_id}")
    except Cancelled:
        _finish_cancel(path, job_id, fence)
        raise
    except ModelError as exc:
        _finish_error(path, job_id, fence, running_revision, exc)
        raise
    except (OSError, TimeoutError) as exc:
        err = ModelError(f"Model request failed: {type(exc).__name__}")
        _finish_error(path, job_id, fence, running_revision, err)
        raise err from exc

    if is_cancelled():
        _finish_cancel(path, job_id, fence)
        raise Cancelled()
    db = store.connect(path)
    try:
        with store.transaction(db):
            cur = db.execute("UPDATE jobs SET state='verifying',result=?,revision=revision+1,reason=NULL,next_action=NULL WHERE id=? AND state='running' AND revision=?", (answer, job_id, running_revision))
            if cur.rowcount != 1:
                return None  # Cancelled, reclaimed or otherwise fenced off.
            db.execute("UPDATE steps SET status='done',lease_until=NULL,result_ref='jobs.result' WHERE job=? AND ordinal=0 AND fence=?", (job_id, fence))
            store.event(db, job_id, "verifying", "Answer committed; completion verification started")
        with store.transaction(db):
            cur = db.execute("UPDATE jobs SET state='done',revision=revision+1 WHERE id=? AND state='verifying' AND revision=?", (job_id, running_revision + 1))
            if cur.rowcount != 1:
                return None
            store.event(db, job_id, "done", "Answer saved locally")
            return answer
    finally:
        db.close()


def _finish_error(path: Path | str, job_id: int, fence: str, revision: int, exc: ModelError) -> None:
    db = store.connect(path)
    try:
        with store.transaction(db):
            cur = db.execute("UPDATE jobs SET state=?,revision=revision+1,reason=?,next_action=?,retry_after=? WHERE id=? AND state='running' AND revision=?", (exc.state, str(exc)[:300], exc.next_action, getattr(exc, "retry_after", None), job_id, revision))
            if cur.rowcount == 1:
                db.execute("UPDATE steps SET status='failed',lease_until=NULL WHERE job=? AND ordinal=0 AND fence=?", (job_id, fence))
                store.event(db, job_id, exc.state, str(exc)[:300])
    finally:
        db.close()


def _finish_cancel(path: Path | str, job_id: int, fence: str) -> None:
    db = store.connect(path)
    try:
        with store.transaction(db):
            db.execute("UPDATE jobs SET state='cancelled',revision=revision+1,reason='Cancelled by user',next_action=NULL WHERE id=? AND state IN ('running','queued','paused','waiting_for_model')", (job_id,))
            db.execute("UPDATE steps SET status='cancelled',lease_until=NULL WHERE job=? AND ordinal=0 AND fence=?", (job_id, fence))
            store.event(db, job_id, "cancelled", "Cancellation observed; partial model output discarded")
    finally:
        db.close()


def cancel(path: Path | str, job_id: int) -> str:
    db = store.connect(path)
    try:
        with store.transaction(db):
            row = db.execute("SELECT state FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                raise ValueError(f"Unknown job {job_id}")
            if row[0] == "done":
                return "Job is already done"
            if row[0] == "cancelled":
                return "Job is already cancelled"
            db.execute("UPDATE jobs SET state='cancelled',revision=revision+1,reason='Cancelled by user',next_action=NULL WHERE id=?", (job_id,))
            db.execute("UPDATE steps SET status='cancelled',lease_until=NULL WHERE job=? AND ordinal=0", (job_id,))
            store.event(db, job_id, "cancelled", "Cancellation requested; any active response will be discarded")
        return "Cancellation recorded"
    finally:
        db.close()
