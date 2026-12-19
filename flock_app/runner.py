"""Bounded local Ollama and explicitly simulated model adapters."""

from __future__ import annotations

import json
import os
import http.client
import queue
import socket
import threading
import time
from email.utils import parsedate_to_datetime
from datetime import timezone
from dataclasses import dataclass
from typing import Callable
from urllib.parse import quote, urlsplit
import uuid

TOWER_BASE = "http://127.0.0.1:8750"
MAX_RESPONSE = 2_000_000
MAX_PROMPT = 10_000


class ModelError(Exception):
    state = "waiting_for_model"
    next_action = "Check that the Control Tower and local Ollama are running and the exact model is installed."


class RateLimited(ModelError):
    state = "paused"
    next_action = "Wait for the recorded retry time, then resume this job."

    def __init__(self, retry_after: float | None = None):
        super().__init__("Local model route returned HTTP 429")
        self.retry_after = retry_after


class Cancelled(Exception):
    pass


@dataclass(frozen=True)
class ModelInfo:
    name: str
    size: int | None
    digest: str | None


def _request(
    path: str,
    body: dict[str, object] | None,
    cancel: Callable[[], bool] | None = None,
    *,
    job_id: str | None = None,
    idempotency_key: str | None = None,
) -> bytes:
    backend = os.environ.get("FLOCK_MODEL_BACKEND", "tower").strip().lower()
    if backend != "tower":
        raise ModelError("FLOCK jobs must use the MSI Control Tower admission bridge")
    if path not in {"tags", "chat", "submit", "status", "cancel", "mode"}:
        raise ValueError("Unsupported local model endpoint")
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    route_path = "submit" if path == "chat" else path
    if route_path == "status" or route_path == "cancel":
        if not job_id or len(job_id) > 80:
            raise ValueError("A valid Tower bridge job ID is required")
        route = f"/api/flock/jobs/{quote(job_id, safe='')}" + ("/cancel" if route_path == "cancel" else "")
    else:
        route = {"tags": "/api/flock/models", "submit": "/api/flock/jobs", "mode": "/api/mode/flock"}[route_path]
    url = urlsplit(TOWER_BASE + route)
    expected_port = 8750
    if url.scheme != "http" or url.hostname != "127.0.0.1" or url.port != expected_port or url.query or url.fragment:
        raise ValueError("FLOCK model requests must remain on the configured local loopback service")
    headers = {"Content-Type": "application/json"}
    protected = route_path in {"submit", "status", "cancel"}
    if protected:
        token = os.environ.get("FLOCK_BRIDGE_TOKEN", "").strip()
        if not token:
            raise ModelError("FLOCK MSI bridge credentials are unavailable; no model request was sent")
        headers.update({"X-Flock-Caller": "flock-msi", "Authorization": f"Bearer {token}"})
    if route_path == "submit":
        headers["Idempotency-Key"] = idempotency_key or str(uuid.uuid4())
    method = "POST" if route_path in {"submit", "cancel", "mode"} else "GET"
    if method == "POST" and data is None:
        data = b"{}"
    deadline = time.monotonic() + (15 if route_path in {"tags", "status", "cancel", "submit"} else 180)
    open_timeout = 15 if route_path in {"tags", "status", "cancel", "submit"} else 180
    connection = http.client.HTTPConnection(url.hostname, url.port, timeout=open_timeout)
    opened: queue.Queue[tuple[bool, object]] = queue.Queue(maxsize=1)

    def open_response() -> None:
        try:
            connection.request(method, url.path, body=data, headers=headers)
            opened.put((True, connection.getresponse()))
        except BaseException as exc:
            opened.put((False, exc))

    opener = threading.Thread(target=open_response, name="flock-ollama-headers", daemon=True)
    opener.start()
    try:
        while True:
            if cancel and cancel():
                connection.close()
                opener.join(timeout=0.2)
                raise Cancelled()
            if time.monotonic() >= deadline:
                connection.close()
                opener.join(timeout=0.2)
                raise TimeoutError("Ollama request exceeded its time limit")
            try:
                succeeded, result = opened.get(timeout=min(0.1, max(0.01, deadline - time.monotonic())))
            except queue.Empty:
                continue
            if not succeeded:
                raise result
            response = result
            break

        status = getattr(response, "status", 200)
        if status == 429:
            raw_retry = response.headers.get("Retry-After") if getattr(response, "headers", None) else None
            try:
                retry = time.time() + max(0, float(raw_retry)) if raw_retry is not None else None
            except (TypeError, ValueError):
                try:
                    retry_date = parsedate_to_datetime(raw_retry)
                    if retry_date.tzinfo is None:
                        retry_date = retry_date.replace(tzinfo=timezone.utc)
                    retry = retry_date.timestamp()
                except (TypeError, ValueError, OverflowError):
                    retry = None
            raise RateLimited(retry)
        if status in (401, 402, 403):
            err = ModelError(f"The local model gateway rejected the request with HTTP {status}; no credential or payment retry was attempted")
            err.state, err.next_action = "failed", "Inspect the local runtime configuration."
            raise err
        if status != 200:
            raise ModelError(f"Ollama returned HTTP {status}")
        declared = response.headers.get("Content-Length") if getattr(response, "headers", None) else None
        if declared is not None:
            try:
                declared_size = int(declared)
            except ValueError as exc:
                raise ModelError("Ollama returned an invalid Content-Length") from exc
            if declared_size < 0 or declared_size > MAX_RESPONSE:
                raise ModelError("Ollama response exceeded the 2 MB limit")
        chunks: list[bytes] = []
        total = 0
        while True:
            if cancel and cancel():
                raise Cancelled()
            if time.monotonic() >= deadline:
                raise TimeoutError("Ollama request exceeded its time limit")
            try:
                read = getattr(response, "read1", response.read)
                chunk = read(4096)
            except (TimeoutError, socket.timeout):
                continue
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_RESPONSE:
                raise ModelError("Ollama response exceeded the 2 MB limit")
            chunks.append(chunk)
        return b"".join(chunks)
    except (TimeoutError, socket.timeout) as exc:
        raise ModelError("Ollama request timed out; the selected model may still be loading") from exc
    except (ConnectionError, OSError, http.client.HTTPException) as exc:
        if cancel and cancel():
            raise Cancelled() from exc
        raise ModelError("Local JamesAI Control Tower bridge is unreachable at 127.0.0.1:8750") from exc
    finally:
        connection.close()
        if "response" in locals():
            response.close()


def list_models() -> list[ModelInfo]:
    try:
        payload = json.loads(_request("tags", None))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ModelError("Ollama returned malformed model JSON") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
        raise ModelError("Ollama model response has no models array")
    result = []
    for item in payload["models"]:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise ModelError("Ollama model response contains an invalid model record")
        name = item["name"]
        if "cloud" in name.lower() or item.get("remote_host") or item.get("remote_model"):
            continue
        size = item.get("size")
        result.append(ModelInfo(name, size if isinstance(size, int) and size >= 0 else None, item.get("digest") if isinstance(item.get("digest"), str) else None))
    return result


def generate(
    goal: str,
    model: str,
    cancel: Callable[[], bool] | None = None,
    *,
    idempotency_key: str | None = None,
) -> str:
    if len(goal) > MAX_PROMPT:
        raise ValueError("Goal is too long")
    if not os.environ.get("FLOCK_BRIDGE_TOKEN", "").strip():
        raise ModelError("FLOCK MSI bridge credentials are unavailable; no model request was sent")
    models = list_models()
    exact = next((m for m in models if m.name == model), None)
    if exact is None:
        raise ModelError(f"Exact local model {model!r} is not installed; Flock never pulls models")
    _request("mode", {}, cancel)
    submitted = _request("submit", {
        "model": model,
        "messages": [
            {"role": "system", "content": "Answer the user's request directly. You have no tools. Never claim that you ran code or changed files."},
            {"role": "user", "content": goal},
        ],
    }, idempotency_key=idempotency_key)
    try:
        submitted_data = json.loads(submitted)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ModelError("The MSI bridge returned malformed submission JSON") from exc
    if not isinstance(submitted_data, dict) or not isinstance(submitted_data.get("job_id"), str):
        raise ModelError("The MSI bridge returned an invalid job identity")
    job_id = submitted_data["job_id"]
    if submitted_data.get("status") not in {"queued", "running", "completed"}:
        raise ModelError("The MSI bridge rejected the job state")
    deadline = time.monotonic() + 180
    cancel_sent = False
    while time.monotonic() < deadline:
        if cancel and cancel() and not cancel_sent:
            _request("cancel", {}, job_id=job_id)
            cancel_sent = True
        raw = _request("status", None, job_id=job_id)
        try:
            status = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ModelError("The MSI bridge returned malformed status JSON") from exc
        if not isinstance(status, dict) or status.get("model") != model:
            raise ModelError("The MSI bridge returned a different model identity")
        state = status.get("status")
        if state == "completed":
            result = status.get("result")
            if not isinstance(result, str) or not result.strip():
                raise ModelError("The MSI bridge completed without a valid answer")
            if len(result.encode("utf-8")) > MAX_RESPONSE:
                raise ModelError("The MSI bridge answer exceeded the 2 MB limit")
            return result
        if state == "cancelled":
            raise Cancelled()
        if state == "failed":
            raise ModelError("The MSI bridge model request failed or returned an invalid reply")
        if state == "uncertain":
            raise ModelError("The MSI bridge has uncertain work after coordinator recovery; GPU admission remains fenced")
        if state not in {"queued", "running", "cancelling"}:
            raise ModelError("The MSI bridge returned an unknown job state")
        if cancel_sent and state == "cancelling":
            time.sleep(0.5)
            continue
        time.sleep(0.5)
    raise ModelError("The MSI bridge request timed out; its GPU reservation remains with the coordinator")


def simulated_answer(goal: str) -> str:
    """Deterministic plumbing fixture; always labeled SIMULATED by the caller."""
    return f"SIMULATED fixture response. No model was called. Input characters: {len(goal)}."
