"""Disposable, in-process admission contract fixture; never contacts a runtime.

The caller names below are synthetic stand-ins for Tower chat, the FLOCK
bridge, and Supermemory. This fixture tests a shared-gate contract only; it
does not import or certify those applications or their live call paths.
"""

from __future__ import annotations

import sqlite3
import threading
import uuid
from contextlib import closing
from pathlib import Path

KNOWN_FIXTURE_CALLERS = frozenset({"tower_chat", "flock_bridge", "supermemory"})


class AdmissionDenied(RuntimeError):
    pass


class AdmissionBusy(RuntimeError):
    pass


class AdmissionFenced(RuntimeError):
    pass


class FakeCancelled(RuntimeError):
    pass


class FakeGPUBackend:
    """A controllable fake generation backend with observable concurrency."""

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._active = 0
        self.max_active = 0
        self.started: list[str] = []
        self._releases: dict[str, threading.Event] = {}
        self._cancelled: set[str] = set()

    @property
    def active(self) -> int:
        with self._condition:
            return self._active

    def generate(self, request_id: str, caller: str, prompt: str) -> str:
        with self._condition:
            self._active += 1
            self.max_active = max(self.max_active, self._active)
            self.started.append(request_id)
            release = self._releases.setdefault(request_id, threading.Event())
            self._condition.notify_all()
        try:
            if not release.wait(5):
                raise TimeoutError(f"Fixture request {request_id} was not released")
            with self._condition:
                if request_id in self._cancelled:
                    raise FakeCancelled(request_id)
            return f"SIMULATED:{caller}:{prompt}"
        finally:
            with self._condition:
                self._active -= 1
                self._condition.notify_all()

    def wait_started(self, count: int, timeout: float = 2.0) -> bool:
        with self._condition:
            return self._condition.wait_for(lambda: len(self.started) >= count, timeout)

    def wait_active(self, count: int, timeout: float = 2.0) -> bool:
        with self._condition:
            return self._condition.wait_for(lambda: self._active == count, timeout)

    def release(self, request_id: str) -> None:
        with self._condition:
            self._releases.setdefault(request_id, threading.Event()).set()
            self._condition.notify_all()

    def cancel(self, request_id: str) -> None:
        with self._condition:
            self._cancelled.add(request_id)
            # Cancellation does not release the fake GPU slot. The backend
            # must acknowledge termination by returning from generate().
            self._condition.notify_all()

    def is_idle(self) -> bool:
        return self.active == 0


class FakeAdmissionController:
    """SQLite-backed single-slot lease contract for disposable tests only."""

    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        self._condition = threading.Condition()
        self._waiting = 0
        with closing(self._connect()) as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS gate_meta (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    generation INTEGER NOT NULL
                );
                INSERT OR IGNORE INTO gate_meta VALUES(1, 0);
                CREATE TABLE IF NOT EXISTS reservation (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    request_id TEXT NOT NULL,
                    caller TEXT NOT NULL,
                    fence TEXT NOT NULL,
                    generation INTEGER NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('active','uncertain'))
                );
                CREATE TABLE IF NOT EXISTS completed (
                    request_id TEXT PRIMARY KEY,
                    caller TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('done','cancelled','failed')),
                    result TEXT NOT NULL
                );
                """
            )
            con.execute("BEGIN IMMEDIATE")
            self.generation = int(con.execute("SELECT generation FROM gate_meta WHERE singleton=1").fetchone()[0]) + 1
            con.execute("UPDATE gate_meta SET generation=? WHERE singleton=1", (self.generation,))
            # A process restart cannot assume its former worker stopped.
            con.execute("UPDATE reservation SET state='uncertain' WHERE singleton=1")
            con.commit()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=3, isolation_level=None)
        con.execute("PRAGMA busy_timeout=3000")
        return con

    def wait_for_waiters(self, count: int, timeout: float = 2.0) -> bool:
        with self._condition:
            return self._condition.wait_for(lambda: self._waiting >= count, timeout)

    def current_fence(self) -> str | None:
        with closing(self._connect()) as con:
            row = con.execute("SELECT fence FROM reservation WHERE singleton=1").fetchone()
            return str(row[0]) if row else None

    def run(self, caller: str, request_id: str, prompt: str, backend: FakeGPUBackend) -> str:
        if caller not in KNOWN_FIXTURE_CALLERS:
            raise AdmissionDenied("Caller is not registered with the shared admission gate")
        if not request_id or len(request_id) > 120:
            raise AdmissionDenied("A bounded request id is required")
        claim = self._claim(caller, request_id)
        if isinstance(claim, tuple):
            status, result = claim
            if status != "done":
                raise AdmissionDenied(f"Request already has terminal fixture state: {status}")
            return result
        fence = claim
        try:
            result = backend.generate(request_id, caller, prompt)
        except FakeCancelled:
            self._complete(request_id, fence, "cancelled", "")
            raise
        except Exception as exc:
            # The fake backend has returned, so the slot can be released, but
            # this idempotency key is terminal and cannot replay generation.
            self._complete(request_id, fence, "failed", type(exc).__name__)
            raise
        self._complete(request_id, fence, "done", result)
        return result

    def _claim(self, caller: str, request_id: str) -> str | tuple[str, str]:
        while True:
            with self._condition:
                with closing(self._connect()) as con:
                    con.execute("BEGIN IMMEDIATE")
                    generation = int(con.execute("SELECT generation FROM gate_meta WHERE singleton=1").fetchone()[0])
                    if generation != self.generation:
                        con.rollback()
                        raise AdmissionFenced("This controller generation is stale")
                    done = con.execute("SELECT caller,status,result FROM completed WHERE request_id=?", (request_id,)).fetchone()
                    if done is not None:
                        if done[0] != caller:
                            con.rollback()
                            raise AdmissionDenied("Request id is bound to a different caller scope")
                        con.commit()
                        return str(done[1]), str(done[2])
                    row = con.execute("SELECT caller,state FROM reservation WHERE singleton=1").fetchone()
                    if row is not None and row[1] == "uncertain":
                        con.rollback()
                        raise AdmissionBusy("GPU state is uncertain after controller restart; new work is fenced")
                    if row is None:
                        fence = uuid.uuid4().hex
                        con.execute(
                            "INSERT INTO reservation VALUES(1,?,?,?,?, 'active')",
                            (request_id, caller, fence, self.generation),
                        )
                        con.commit()
                        return fence
                    con.commit()
                self._waiting += 1
                try:
                    self._condition.wait(0.05)
                finally:
                    self._waiting -= 1

    def _complete(self, request_id: str, fence: str, status: str, result: str) -> None:
        with self._condition:
            with closing(self._connect()) as con:
                con.execute("BEGIN IMMEDIATE")
                generation = int(con.execute("SELECT generation FROM gate_meta WHERE singleton=1").fetchone()[0])
                row = con.execute(
                    "SELECT request_id,caller,state FROM reservation WHERE singleton=1 AND fence=? AND generation=?",
                    (fence, self.generation),
                ).fetchone()
                if generation != self.generation or row is None or row[2] != "active" or row[0] != request_id:
                    con.rollback()
                    raise AdmissionFenced("Stale completion cannot release a newer admission reservation")
                con.execute("INSERT INTO completed(request_id,caller,status,result) VALUES(?,?,?,?)", (request_id, row[1], status, result))
                con.execute("DELETE FROM reservation WHERE singleton=1 AND fence=?", (fence,))
                con.commit()
            self._condition.notify_all()

    def recover_if_idle(self, fence: str, *, backend_idle: bool) -> None:
        """Clear only a restarted, uncertain fixture lease after fake idle proof."""
        if not backend_idle:
            raise AdmissionBusy("Fake backend is still active; reservation remains fenced")
        with self._condition, closing(self._connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            generation = int(con.execute("SELECT generation FROM gate_meta WHERE singleton=1").fetchone()[0])
            if generation != self.generation:
                con.rollback()
                raise AdmissionFenced("Only the current controller may recover a reservation")
            row = con.execute(
                "SELECT state FROM reservation WHERE singleton=1 AND fence=?",
                (fence,),
            ).fetchone()
            if row is None or row[0] != "uncertain":
                con.rollback()
                raise AdmissionFenced("No matching uncertain reservation exists")
            con.execute("DELETE FROM reservation WHERE singleton=1 AND fence=?", (fence,))
            con.commit()
            self._condition.notify_all()
