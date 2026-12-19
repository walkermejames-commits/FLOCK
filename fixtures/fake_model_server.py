"""Explicit local HTTP fixture for FLOCK admission and Desk acceptance tests.

It binds an ephemeral 127.0.0.1 port only. Responses are synthetic and never
fall through to Ollama, Tower, a cloud provider, or a real model.
"""

from __future__ import annotations

import http.client
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import urlsplit

from flock_app.runner import ModelError, ModelInfo


class FakeLocalModelServer:
    model_name = "fixture-local:simulated"

    def __init__(self) -> None:
        self.requests: list[dict[str, object]] = []
        self._lock = threading.Lock()
        self._chat_responses: list[tuple[int, bytes, float]] = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, _format: str, *_args: object) -> None:
                return

            def _send(self, status: int, value: object) -> None:
                payload = json.dumps(value).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(payload)

            def do_GET(self) -> None:  # noqa: N802
                if self.path != "/api/tags":
                    self._send(404, {"error": "unknown fixture route"})
                    return
                self._send(200, {"models": [{"name": owner.model_name, "size": 0, "digest": "fixture-only"}]})

            def do_POST(self) -> None:  # noqa: N802
                if self.path != "/api/chat":
                    self._send(404, {"error": "unknown fixture route"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 <= length <= 20_000:
                        raise ValueError("bad fixture request size")
                    body = json.loads(self.rfile.read(length))
                    model = body["model"]
                    messages = body["messages"]
                    prompt = messages[-1]["content"]
                    if model != owner.model_name or not isinstance(prompt, str):
                        raise ValueError("unexpected fixture request")
                except (ValueError, KeyError, TypeError, json.JSONDecodeError):
                    self._send(400, {"error": "invalid fixture payload"})
                    return
                with owner._lock:
                    owner.requests.append({"model": model, "prompt": prompt})
                    planned = owner._chat_responses.pop(0) if owner._chat_responses else None
                if planned is None:
                    self._send(200, {"model": model, "message": {"role": "assistant", "content": f"SIMULATED local fixture answer for {len(prompt)} characters."}, "done": True})
                else:
                    status, payload, delay = planned
                    if delay:
                        time.sleep(delay)
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    try:
                        self.wfile.write(payload)
                    except OSError:
                        # A timeout test deliberately closes the client first.
                        pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self._thread.start()
        self.host, self.port = self._server.server_address

    def plan_chat_response(self, status: int, payload: bytes, *, delay: float = 0) -> None:
        """Queue one deterministic failure for the next accepted fake chat request."""
        if not 100 <= status <= 599 or len(payload) > 20_000 or not 0 <= delay <= 10:
            raise ValueError("Invalid synthetic fixture response plan")
        with self._lock:
            self._chat_responses.append((status, payload, delay))

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2)


class FakeHttpAdmissionAdapter:
    adapter_key = "test_fixture_http"
    provider_label = "SIMULATED local HTTP fixture · no GPU or external provider"

    def __init__(self, host: str, port: int, *, timeout: float = 5.0) -> None:
        if host != "127.0.0.1" or not 1 <= port <= 65535 or not 0.01 <= timeout <= 5:
            raise ValueError("Fake adapter requires an ephemeral loopback fixture server")
        self.host, self.port = host, port
        self.timeout = timeout
        self.external_requests = 0

    def list_models(self) -> list[ModelInfo]:
        body = self._request("GET", "/api/tags")
        try:
            data = json.loads(body)
            models = data["models"]
            if len(models) != 1 or models[0]["name"] != FakeLocalModelServer.model_name:
                raise ValueError
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ModelError("Synthetic local fixture returned invalid model metadata") from exc
        return [ModelInfo(FakeLocalModelServer.model_name, 0, "fixture-only")]

    def generate(self, goal: str, model: str, cancel: Callable[[], bool] | None = None, *, idempotency_key: str | None = None) -> str:
        if cancel and cancel():
            from flock_app.runner import Cancelled
            raise Cancelled()
        if model != FakeLocalModelServer.model_name:
            raise ModelError("Synthetic local fixture refuses an unlisted model")
        if not isinstance(goal, str) or len(goal) > 10_000:
            raise ModelError("Synthetic fixture goal is invalid")
        body = self._request("POST", "/api/chat", {"model": model, "messages": [{"role": "user", "content": goal}], "stream": False})
        if cancel and cancel():
            from flock_app.runner import Cancelled
            raise Cancelled()
        try:
            data = json.loads(body)
            if data.get("model") != model or data.get("done") is not True:
                raise ValueError
            answer = data["message"]["content"]
            if not isinstance(answer, str) or not answer.startswith("SIMULATED local fixture answer"):
                raise ValueError
            return answer
        except (AttributeError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ModelError("Synthetic local fixture returned malformed completion") from exc

    def _request(self, method: str, path: str, payload: dict[str, object] | None = None) -> bytes:
        if self.host != "127.0.0.1":
            raise ModelError("Fixture route escaped loopback; request blocked")
        connection = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            encoded = json.dumps(payload).encode("utf-8") if payload is not None else None
            connection.request(method, path, body=encoded, headers={"Content-Type": "application/json"})
            response = connection.getresponse()
            raw = response.read(20_001)
            if response.status != 200 or len(raw) > 20_000:
                raise ModelError(f"Synthetic local fixture returned HTTP {response.status}")
            return raw
        except OSError as exc:
            raise ModelError("Synthetic local fixture server unavailable") from exc
        finally:
            connection.close()
