"""Ephemeral pairing and typed worker envelopes; transport is intentionally not enabled."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any, Callable


TASKS = {"index_excerpt", "search_excerpt", "hash_files", "extract_text"}
MAX_JOB_BYTES = 1_000_000
MAX_REPLY_BYTES = 1_000_000


class WorkerError(ValueError):
    pass


def _canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _mac(token: bytes, value: object) -> str:
    return hmac.new(token, _canonical(value), hashlib.sha256).hexdigest()


@dataclass
class Pairing:
    project: str
    paths: frozenset[str]
    expires_at: float
    memory_limit_bytes: int
    time_limit_seconds: int
    code: str
    used: bool = False


@dataclass
class WorkerCredential:
    worker_id: str
    project: str
    paths: frozenset[str]
    expires_at: float
    memory_limit_bytes: int
    time_limit_seconds: int
    token: bytes


class PairingAuthority:
    """Secrets stay in process memory; restart revokes every temporary pairing."""

    def __init__(self, clock: Callable[[], float] = time.time):
        self.clock = clock
        self._pairings: dict[str, Pairing] = {}
        self._workers: dict[str, WorkerCredential] = {}
        self._issued: dict[str, dict[str, Any]] = {}
        self._completed: set[tuple[str, str]] = set()

    def create_code(self, project: str, paths: list[str], *, ttl_seconds: int = 300, memory_limit_bytes: int = 256 * 1024**2, time_limit_seconds: int = 120) -> dict[str, Any]:
        clean_paths = frozenset(paths)
        if not project.strip() or len(project) > 120 or not clean_paths or any(not p or p.startswith(("/", "\\")) or ".." in p.split("/") or ".." in p.split("\\") or ":" in p for p in clean_paths):
            raise WorkerError("Pairing needs a project and safe, project-relative file scopes")
        if not 30 <= ttl_seconds <= 600 or not 1 <= memory_limit_bytes <= 8 * 1024**3 or not 1 <= time_limit_seconds <= 600:
            raise WorkerError("Pairing expiry or resource limits are outside supported bounds")
        code = secrets.token_urlsafe(24)
        pairing = Pairing(project, clean_paths, self.clock() + ttl_seconds, memory_limit_bytes, time_limit_seconds, code)
        self._pairings[hashlib.sha256(code.encode()).hexdigest()] = pairing
        return {"code": code, "project": project, "scoped_paths": sorted(clean_paths), "expires_at": pairing.expires_at, "memory_limit_bytes": memory_limit_bytes, "time_limit_seconds": time_limit_seconds, "single_use": True, "transport": "not enabled; exchange only over an authenticated encrypted channel"}

    def redeem(self, code: str, worker_id: str) -> WorkerCredential:
        if not worker_id or len(worker_id) > 120:
            raise WorkerError("Invalid worker id")
        key = hashlib.sha256(code.encode()).hexdigest()
        pairing = self._pairings.get(key)
        if pairing is None or pairing.used or pairing.expires_at <= self.clock():
            raise WorkerError("Pairing code is invalid, expired or already used")
        pairing.used = True
        del self._pairings[key]
        credential = WorkerCredential(worker_id, pairing.project, pairing.paths, pairing.expires_at, pairing.memory_limit_bytes, pairing.time_limit_seconds, secrets.token_bytes(32))
        self._workers[worker_id] = credential
        return credential

    def revoke(self, worker_id: str) -> None:
        self._workers.pop(worker_id, None)
        for key in [key for key, value in self._issued.items() if value["worker_id"] == worker_id]:
            self._issued.pop(key, None)

    def issue_job(self, worker_id: str, job_id: str, project: str, task: str, files: list[dict[str, str]], *, visibility: str = "ordinary") -> dict[str, Any]:
        credential = self._credential(worker_id)
        if project != credential.project:
            raise WorkerError("Worker is paired to a different project")
        if visibility != "ordinary":
            raise WorkerError("Only explicitly approved ordinary-scope excerpts may be sent to workers; private and sensitive inputs are blocked")
        if task not in TASKS:
            raise WorkerError("Worker task is not in the deterministic allowlist")
        if not job_id or len(job_id) > 120 or not files:
            raise WorkerError("Worker job needs an id and at least one approved excerpt")
        if job_id in self._issued or any(done_job == job_id for _, done_job in self._completed):
            raise WorkerError("Worker job id has already been used")
        checked = []
        total = 0
        for item in files:
            if set(item) != {"path", "content", "sha256"} or not all(isinstance(v, str) for v in item.values()):
                raise WorkerError("Each input must contain only path, content and sha256")
            path, content, expected = item["path"], item["content"], item["sha256"]
            if path not in credential.paths or ".." in path.split("/") or ".." in path.split("\\"):
                raise WorkerError("Input is outside the paired project scope")
            raw = content.encode("utf-8")
            actual = hashlib.sha256(raw).hexdigest()
            if not hmac.compare_digest(actual, expected):
                raise WorkerError("Input hash does not match the coordinator's approved excerpt")
            total += len(raw)
            checked.append({"path": path, "content": content, "sha256": actual})
        if total > MAX_JOB_BYTES or total > credential.memory_limit_bytes:
            raise WorkerError("Approved worker input exceeds its resource ceiling")
        unsigned = {"version": 1, "job_id": job_id, "worker_id": worker_id, "project": project, "task": task, "files": checked, "expires_at": min(self.clock() + credential.time_limit_seconds, credential.expires_at), "memory_limit_bytes": credential.memory_limit_bytes, "time_limit_seconds": credential.time_limit_seconds}
        envelope = {**unsigned, "signature": _mac(credential.token, unsigned)}
        self._issued[job_id] = {"worker_id": worker_id, "project": project, "signature": envelope["signature"], "expires_at": envelope["expires_at"]}
        return envelope

    def verify_job(self, worker_id: str, envelope: dict[str, Any], expected_project: str) -> None:
        credential = self._credential(worker_id)
        signature = envelope.get("signature")
        unsigned = {k: v for k, v in envelope.items() if k != "signature"}
        if set(envelope) != {"version", "job_id", "worker_id", "project", "task", "files", "expires_at", "memory_limit_bytes", "time_limit_seconds", "signature"}:
            raise WorkerError("Worker envelope contains unknown or missing fields")
        if not isinstance(signature, str) or not hmac.compare_digest(signature, _mac(credential.token, unsigned)):
            raise WorkerError("Worker envelope signature is invalid")
        if envelope["worker_id"] != worker_id or envelope["project"] != expected_project or expected_project != credential.project:
            raise WorkerError("Worker envelope identity or project scope mismatch")
        if envelope["expires_at"] <= self.clock() or envelope["expires_at"] > credential.expires_at:
            raise WorkerError("Worker envelope expired or exceeds the pairing expiry")
        if envelope["task"] not in TASKS or envelope["memory_limit_bytes"] > credential.memory_limit_bytes or envelope["time_limit_seconds"] > credential.time_limit_seconds:
            raise WorkerError("Worker envelope exceeds capability or resource limits")
        for item in envelope["files"]:
            if item["path"] not in credential.paths or hashlib.sha256(item["content"].encode("utf-8")).hexdigest() != item["sha256"]:
                raise WorkerError("Worker envelope contains an unscoped or changed input")

    def sign_reply(self, credential: WorkerCredential, envelope: dict[str, Any], result: str) -> dict[str, Any]:
        if len(result.encode("utf-8")) > MAX_REPLY_BYTES:
            raise WorkerError("Worker reply exceeds the 1 MB limit")
        unsigned = {"job_id": envelope["job_id"], "worker_id": credential.worker_id, "project": credential.project, "result": result, "result_sha256": hashlib.sha256(result.encode("utf-8")).hexdigest(), "issued_envelope_signature": envelope["signature"]}
        return {**unsigned, "signature": _mac(credential.token, unsigned)}

    def accept_reply(self, worker_id: str, reply: dict[str, Any], expected_project: str) -> dict[str, Any]:
        credential = self._credential(worker_id)
        if not isinstance(reply, dict):
            raise WorkerError("Worker reply must be a JSON object")
        job_id = reply.get("job_id")
        if isinstance(job_id, str) and (worker_id, job_id) in self._completed:
            raise WorkerError("Duplicate worker reply refused")
        issued = self._issued.get(job_id)
        signature = reply.get("signature")
        unsigned = {k: v for k, v in reply.items() if k != "signature"}
        if set(reply) != {"job_id", "worker_id", "project", "result", "result_sha256", "issued_envelope_signature", "signature"}:
            raise WorkerError("Worker reply contains unknown or missing fields")
        if not isinstance(signature, str) or not hmac.compare_digest(signature, _mac(credential.token, unsigned)):
            raise WorkerError("Worker reply signature is invalid")
        if issued is None or issued["worker_id"] != worker_id or issued["project"] != expected_project or reply["project"] != expected_project or reply["worker_id"] != worker_id:
            raise WorkerError("Worker reply has no matching authorized job")
        if not isinstance(reply["result"], str) or len(reply["result"].encode("utf-8")) > MAX_REPLY_BYTES:
            raise WorkerError("Worker reply result must be text within the 1 MB limit")
        if issued["expires_at"] <= self.clock() or reply["issued_envelope_signature"] != issued["signature"]:
            raise WorkerError("Worker reply is expired or bound to a different job envelope")
        if hashlib.sha256(reply["result"].encode("utf-8")).hexdigest() != reply["result_sha256"]:
            raise WorkerError("Worker reply hash mismatch")
        replay_key = (worker_id, job_id)
        if replay_key in self._completed:
            raise WorkerError("Duplicate worker reply refused")
        self._completed.add(replay_key)
        self._issued.pop(job_id, None)
        return {"job_id": job_id, "result": reply["result"], "origin": "untrusted_worker", "verified": False}

    def _credential(self, worker_id: str) -> WorkerCredential:
        credential = self._workers.get(worker_id)
        if credential is None or credential.expires_at <= self.clock():
            self.revoke(worker_id)
            raise WorkerError("Worker is revoked or its pairing expired")
        return credential
