"""Bounded local Ollama and explicitly simulated model adapters."""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from datetime import timezone
from dataclasses import dataclass
from typing import Callable

BASE = "http://127.0.0.1:11434/api/"
MAX_RESPONSE = 2_000_000
MAX_PROMPT = 10_000


class ModelError(Exception):
    state = "waiting_for_model"
    next_action = "Check that Ollama is running and the exact model is installed."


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


def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request(path: str, body: dict[str, object] | None, cancel: Callable[[], bool] | None = None) -> bytes:
    if path not in {"tags", "chat"}:
        raise ValueError("Unsupported Ollama endpoint")
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/json"}, method="GET" if data is None else "POST")
    deadline = time.monotonic() + (15 if path == "tags" else 180)
    try:
        # Ollama may spend a while loading a cold model before sending headers.
        # Give that phase the same explicit bound as the whole chat request;
        # after headers arrive, shorten socket reads so cancellation is polled.
        open_timeout = 15 if path == "tags" else 180
        with _opener().open(req, timeout=open_timeout) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise ModelError(f"Ollama returned HTTP {status}")
            if path == "chat":
                try:
                    response.fp.raw._sock.settimeout(3)
                except AttributeError:
                    pass  # Lightweight test doubles need no socket adjustment.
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
                    chunk = response.read(4096)
                except (TimeoutError, socket.timeout):
                    continue
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_RESPONSE:
                    raise ModelError("Ollama response exceeded the 2 MB limit")
                chunks.append(chunk)
            return b"".join(chunks)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raw_retry = exc.headers.get("Retry-After") if exc.headers else None
            try:
                retry = time.time() + max(0, float(raw_retry)) if raw_retry is not None else None
            except ValueError:
                try:
                    retry_date = parsedate_to_datetime(raw_retry)
                    if retry_date.tzinfo is None:
                        retry_date = retry_date.replace(tzinfo=timezone.utc)
                    retry = retry_date.timestamp()
                except (TypeError, ValueError, OverflowError):
                    retry = None
            raise RateLimited(retry) from exc
        if exc.code in (401, 402, 403):
            err = ModelError(f"Ollama rejected the request with HTTP {exc.code}; no credential or payment retry was attempted")
            err.state, err.next_action = "failed", "Inspect the local runtime configuration."
            raise err from exc
        raise ModelError(f"Ollama returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise ModelError("Ollama is unreachable at 127.0.0.1:11434") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise ModelError("Ollama request timed out; the selected model may still be loading") from exc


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


def generate(goal: str, model: str, cancel: Callable[[], bool] | None = None) -> str:
    if len(goal) > MAX_PROMPT:
        raise ValueError("Goal is too long")
    models = list_models()
    exact = next((m for m in models if m.name == model), None)
    if exact is None:
        raise ModelError(f"Exact local model {model!r} is not installed; Flock never pulls models")
    raw = _request("chat", {
        "model": model,
        "stream": True,
        "think": False,
        "options": {"num_ctx": 4096, "num_predict": 768},
        "messages": [
            {"role": "system", "content": "Answer the user's request directly. You have no tools. Never claim that you ran code or changed files."},
            {"role": "user", "content": goal},
        ],
    }, cancel)
    if cancel and cancel():
        raise Cancelled()
    try:
        # stream=True uses Ollama's newline-delimited JSON protocol. Accept a
        # single JSON object too for compatibility with older local runtimes.
        records = [json.loads(line) for line in raw.splitlines() if line.strip()]
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ModelError("Ollama returned malformed chat JSON") from exc
    if not records or any(not isinstance(record, dict) for record in records):
        raise ModelError("Ollama chat response must contain JSON objects")
    answer_parts: list[str] = []
    completed = False
    for response in records:
        response_model = response.get("model")
        if response_model is not None and response_model != model:
            raise ModelError("Ollama responded with a different model identity")
        msg = response.get("message")
        if msg is not None:
            if not isinstance(msg, dict):
                raise ModelError("Ollama returned a malformed chat message")
            content = msg.get("content", "")
            if not isinstance(content, str):
                raise ModelError("Ollama returned malformed answer content")
            answer_parts.append(content)
        if response.get("done") is True:
            if response.get("done_reason") == "length":
                raise ModelError("Ollama answer was incomplete; resume to retry")
            completed = True
    answer = "".join(answer_parts)
    if not answer.strip():
        raise ModelError("Ollama returned an empty or malformed answer")
    if not completed:
        raise ModelError("Ollama answer was incomplete; resume to retry")
    return answer


def simulated_answer(goal: str) -> str:
    """Deterministic plumbing fixture; always labeled SIMULATED by the caller."""
    return f"SIMULATED fixture response. No model was called. Input characters: {len(goal)}."
