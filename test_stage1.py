"""Stage 1 failure/recovery tests. All model responses are deterministic fixtures."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fixtures.timeout_bug import effective_timeout as buggy_timeout
from fixtures.timeout_fixed import effective_timeout as fixed_timeout
from flock_app import db
from flock_app import editing
from flock_app.jobs import JobBusy, cancel, run_job
from flock_app.runner import Cancelled, ModelError, RateLimited, _request, generate


class Stage1Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "test.sqlite3"
        con = db.connect(self.path)
        self.job = db.create_job(con, "fixture", "Say hello", "tiny")
        con.close()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_success_is_committed_and_done_resume_does_not_call_model(self) -> None:
        with patch("flock_app.jobs.generate", return_value="hello") as model:
            self.assertEqual(run_job(self.path, self.job), "hello")
            self.assertEqual(run_job(self.path, self.job), "hello")
            model.assert_called_once()
        con = db.connect(self.path)
        row = con.execute("SELECT state,result FROM jobs WHERE id=?", (self.job,)).fetchone()
        self.assertEqual(tuple(row), ("done", "hello"))
        con.close()

    def test_duplicate_resume_cannot_claim_live_lease(self) -> None:
        started, release = threading.Event(), threading.Event()

        def slow(*_args):
            started.set()
            release.wait(2)
            return "ok"

        with patch("flock_app.jobs.generate", side_effect=slow):
            thread = threading.Thread(target=run_job, args=(self.path, self.job))
            thread.start()
            self.assertTrue(started.wait(1))
            with self.assertRaises(JobBusy):
                run_job(self.path, self.job)
            release.set()
            thread.join(2)
            self.assertFalse(thread.is_alive())

    def test_cancellation_fences_off_late_output(self) -> None:
        started, release = threading.Event(), threading.Event()

        def slow(*_args):
            started.set()
            release.wait(2)
            return "must not be saved"

        with patch("flock_app.jobs.generate", side_effect=slow):
            output: list[object] = []

            def worker() -> None:
                try:
                    output.append(run_job(self.path, self.job))
                except Exception as exc:  # cancellation is the expected worker exit
                    output.append(exc)

            thread = threading.Thread(target=worker)
            thread.start()
            self.assertTrue(started.wait(1))
            self.assertEqual(cancel(self.path, self.job), "Cancellation recorded")
            release.set()
            thread.join(2)
        con = db.connect(self.path)
        row = con.execute("SELECT state,result FROM jobs WHERE id=?", (self.job,)).fetchone()
        con.close()
        self.assertEqual(row["state"], "cancelled")
        self.assertIsNone(row["result"])

    def test_malformed_json_is_rejected(self) -> None:
        with patch("flock_app.runner._request", side_effect=[b'{"models":[{"name":"tiny"}]}', b"{"]):
            with self.assertRaisesRegex(ModelError, "malformed chat JSON"):
                generate("hello", "tiny")

    def test_model_identity_and_completion_are_validated(self) -> None:
        response = {"model": "other", "message": {"content": "answer"}, "done": True}
        with patch("flock_app.runner._request", side_effect=[b'{"models":[{"name":"tiny"}]}', json.dumps(response).encode()]):
            with self.assertRaisesRegex(ModelError, "different model identity"):
                generate("hello", "tiny")
        response["model"] = "tiny"
        response["done"] = False
        with patch("flock_app.runner._request", side_effect=[b'{"models":[{"name":"tiny"}]}', json.dumps(response).encode()]):
            with self.assertRaisesRegex(ModelError, "incomplete"):
                generate("hello", "tiny")

    def test_outage_waits_for_model_and_preserves_goal(self) -> None:
        with patch("flock_app.jobs.generate", side_effect=ModelError("Ollama is unreachable")):
            with self.assertRaises(ModelError):
                run_job(self.path, self.job)
        con = db.connect(self.path)
        row = con.execute("SELECT state,goal FROM jobs WHERE id=?", (self.job,)).fetchone()
        con.close()
        self.assertEqual(tuple(row), ("waiting_for_model", "Say hello"))

    def test_mid_stream_failure_is_not_marked_complete_and_can_resume(self) -> None:
        with patch("flock_app.jobs.generate", side_effect=[ModelError("response stream ended early"), "recovered"]):
            with self.assertRaises(ModelError):
                run_job(self.path, self.job)
            con = db.connect(self.path)
            self.assertEqual(con.execute("SELECT state FROM jobs WHERE id=?", (self.job,)).fetchone()[0], "waiting_for_model")
            con.close()
            self.assertEqual(run_job(self.path, self.job), "recovered")

    def test_cancellation_is_checked_between_response_chunks(self) -> None:
        class Response:
            status = 200

            def __init__(self):
                self.calls = 0

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _size):
                self.calls += 1
                return b"partial" if self.calls == 1 else b""

        response = Response()
        checks = iter((False, True))
        with patch("flock_app.runner._opener") as opener:
            opener.return_value.open.return_value = response
            with self.assertRaises(Cancelled):
                _request("chat", {"model": "tiny"}, lambda: next(checks))

    def test_429_records_retry_after_and_parks_route(self) -> None:
        retry_time = time.time() + 30
        with patch("flock_app.jobs.generate", side_effect=RateLimited(retry_time)):
            with self.assertRaises(RateLimited):
                run_job(self.path, self.job)
        con = db.connect(self.path)
        row = con.execute("SELECT state,retry_after FROM jobs WHERE id=?", (self.job,)).fetchone()
        con.close()
        self.assertEqual(row["state"], "paused")
        self.assertEqual(row["retry_after"], retry_time)
        with self.assertRaises(JobBusy):
            run_job(self.path, self.job, clock=lambda: retry_time - 1)
        with patch("flock_app.jobs.generate", return_value="after cooldown"):
            self.assertEqual(run_job(self.path, self.job, clock=lambda: retry_time + 1), "after cooldown")

    def test_expired_lease_can_be_reclaimed_with_new_fence(self) -> None:
        con = db.connect(self.path)
        con.execute("UPDATE jobs SET state='running',revision=1 WHERE id=?", (self.job,))
        con.execute("UPDATE steps SET status='running',lease_until=?,fence='old' WHERE job=?", (time.time() - 1, self.job))
        con.close()
        with patch("flock_app.jobs.generate", return_value="fresh"):
            self.assertEqual(run_job(self.path, self.job), "fresh")
        con = db.connect(self.path)
        row = con.execute("SELECT state,result FROM jobs WHERE id=?", (self.job,)).fetchone()
        fence = con.execute("SELECT fence FROM steps WHERE job=?", (self.job,)).fetchone()[0]
        con.close()
        self.assertEqual(tuple(row), ("done", "fresh"))
        self.assertNotEqual(fence, "old")


class Stage2Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "project"
        self.root.mkdir()
        self.state = Path(self.temp.name) / "state"
        self.settings = self.root / "settings.json"
        self.original = b'{"retry_count": 3, "theme": "dark"}\n'
        self.settings.write_bytes(self.original)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def action(self, old: str, new: str) -> str:
        return json.dumps({"version": 1, "action": "replace_exact", "arguments": {"path": "settings.json", "old": old, "new": new, "base_sha256": editing.digest(self.original)}, "expected_observation": "retry_count is zero", "step_id": "fixture-1"})

    def test_retry_count_fixture_rejects_false_and_unrelated_changes(self) -> None:
        self.assertEqual(editing._retry_validator(self.original, b'{"retry_count": false, "theme": "dark"}\n'), "fail: only retry_count may change from 3 to 0")
        self.assertEqual(editing._retry_validator(self.original, b'{"retry_count": 0, "theme": "light"}\n'), "fail: only retry_count may change from 3 to 0")
        self.assertEqual(editing._retry_validator(self.original, b'{"retry_count": 0, "theme": "dark"}\n'), "pass")

    def test_stage_preview_apply_and_byte_for_byte_undo(self) -> None:
        proposal = editing.propose(self.root, "fixture", self.action('"retry_count": 3', '"retry_count": 0'), self.state)
        self.assertEqual(self.settings.read_bytes(), self.original)
        self.assertIn('"retry_count": 0', proposal["diff"])
        applied = editing.apply(self.root, "fixture", proposal["id"], proposal["approval"], self.state)
        self.assertEqual(applied["state"], "applied")
        self.assertEqual(json.loads(self.settings.read_text())["retry_count"], 0)
        self.assertEqual(editing.undo(proposal["id"], self.state), "byte-for-byte undo completed")
        self.assertEqual(self.settings.read_bytes(), self.original)

    def test_stale_approval_refused(self) -> None:
        proposal = editing.propose(self.root, "fixture", self.action('"retry_count": 3', '"retry_count": 0'), self.state)
        self.settings.write_text('{"retry_count": 3, "theme": "changed"}\n', encoding="utf-8")
        with self.assertRaisesRegex(editing.EditError, "Original changed"):
            editing.apply(self.root, "fixture", proposal["id"], proposal["approval"], self.state)

    def test_project_escape_and_symlink_are_refused(self) -> None:
        with self.assertRaises(editing.EditError):
            editing.checked_file(self.root, "../outside.txt")
        link = self.root / "link.txt"
        try:
            link.symlink_to(self.settings)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation is unavailable in this environment")
        with self.assertRaises(editing.EditError):
            editing.checked_file(self.root, "link.txt")

    def test_timeout_fixture_reproduces_bug_and_proves_fix_for_three_inputs(self) -> None:
        self.assertEqual(buggy_timeout(0), 30)  # red: zero is replaced by default
        self.assertEqual([fixed_timeout(value) for value in (0, None, 5)], [0, 30, 5])


if __name__ == "__main__":
    unittest.main()
