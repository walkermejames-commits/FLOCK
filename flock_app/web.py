"""Optional authenticated loopback desk. It never exposes Private Studio or peer routes."""
from __future__ import annotations

import hmac
import hashlib
import http.cookies
import json
import os
import re
import secrets
import shutil
import sqlite3
import socket
import subprocess
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import admission, connections, db, finish, jobs as job_ops, llama_cpp, memory, personas, studio
from .jobs import JobBusy, cancel, run_job
from .runner import ModelError, list_models

MAX_BODY = 64_000
ASSET_DIR = Path(__file__).parent / "web_assets"


def _packet_from_body(body: dict[str, object]) -> connections.HandoverPacket:
    allowed = {"objective", "constraints", "source_hashes", "excerpts", "verified_progress", "failed_attempts", "pending_decision", "response_schema", "private", "provider", "digest", "approval_id"}
    if set(body) - allowed:
        raise ValueError("Handover packet contains unknown fields")
    def text_field(key: str, default: str = "") -> str:
        value = body.get(key, default)
        if not isinstance(value, str):
            raise ValueError(f"{key} must be text")
        return value

    def lines_field(key: str) -> tuple[str, ...]:
        value = body.get(key, [])
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            raise ValueError(f"{key} must be a list of text")
        return tuple(value)

    private = body.get("private", False)
    if not isinstance(private, bool):
        raise ValueError("private must be a boolean")
    packet = connections.HandoverPacket(
        objective=text_field("objective"), constraints=lines_field("constraints"),
        source_hashes=lines_field("source_hashes"), excerpts=lines_field("excerpts"),
        verified_progress=lines_field("verified_progress"), failed_attempts=lines_field("failed_attempts"),
        pending_decision=text_field("pending_decision"), response_schema=text_field("response_schema"),
        private=private,
    )
    packet.validate()
    return packet


class DeskServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, port: int = 8765, data_dir: Path | str | None = None, access_token: str | None = None, tailscale_host: str | None = None, model_adapter: admission.LocalModelAdmission | None = None):
        if tailscale_host is not None and not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+ts\.net", tailscale_host.lower()):
            raise ValueError("Tailscale host must be a DNS name ending in .ts.net")
        self.tailscale_host = tailscale_host.lower() if tailscale_host else None
        self.cpu_validation = getattr(model_adapter, "adapter_key", None) == "desk_cpu_validation"
        if self.cpu_validation and (data_dir is None or tailscale_host is not None):
            raise ValueError("CPU validation requires an explicit data directory and loopback only")
        self.host_id = "this_cpu" if self.cpu_validation else "msi"
        self.host_label = "This computer (CPU validation)" if self.cpu_validation else "This computer (MSI)"
        self.data_path = Path(data_dir).resolve() if data_dir else db.default_data_dir()
        self.data_path.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            try:
                self.data_path.chmod(0o700)
            except OSError:
                pass
        self.database = self.data_path / "flock.sqlite3"
        self.access_token: str | None = access_token or secrets.token_urlsafe(32)
        self._sessions: dict[str, tuple[str, float]] = {}
        self._sessions_lock = threading.Lock()
        self._job_lock = threading.Lock()
        self._job_threads: set[threading.Thread] = set()
        self._job_threads_lock = threading.Lock()
        self.connections = connections.ConnectionDesk()
        self.model_adapter = model_adapter or admission.TowerAdmissionAdapter(
            lambda: list_models(),
            lambda *args, **kwargs: job_ops.generate(*args, **kwargs),
        )
        admission.validate_adapter(self.model_adapter)
        self.openai_routes = connections.OpenAIResponsesAdapter()
        self._handover_approvals: dict[str, tuple[str, connections.Consent]] = {}
        self._handover_lock = threading.Lock()
        self._persona_profiles: dict[str, dict[str, object]] = {}
        self._persona_previews: dict[str, dict[str, object]] = {}
        self._persona_lock = threading.Lock()
        self.persona_path = self.data_path / "personas"
        self.port = port
        super().__init__(("127.0.0.1", port), _handler_for(self))
        self.port = self.server_address[1]


def _handler_for(server: DeskServer) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "FlockDesk/0.1"
        sys_version = ""

        def log_message(self, _format: str, *_args: object) -> None:
            # Request paths and query strings can contain project names. Keep access logs off.
            return

        def _host_ok(self) -> bool:
            host = self.headers.get("Host", "")
            local = host == f"127.0.0.1:{server.port}"
            tailnet = server.tailscale_host is not None and host in {server.tailscale_host, server.tailscale_host + ":443"}
            return local or tailnet

        def _origin_ok(self) -> bool:
            origin = self.headers.get("Origin")
            local = origin == f"http://127.0.0.1:{server.port}"
            tailnet = server.tailscale_host is not None and origin == f"https://{server.tailscale_host}"
            return local or tailnet

        def _headers(self, content_type: str) -> None:
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")

        def _send(self, status: int, payload: bytes, content_type: str, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self._headers(content_type)
            for key, value in (extra_headers or {}).items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _json(self, status: int, value: object, extra_headers: dict[str, str] | None = None) -> None:
            self._send(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", extra_headers)

        def _body(self) -> dict[str, object]:
            declared = self.headers.get("Content-Length")
            try:
                length = int(declared or "0")
            except ValueError as exc:
                raise ValueError("Invalid request length") from exc
            if not 0 <= length <= MAX_BODY:
                raise ValueError("Request body exceeds the 64 KB limit")
            raw = self.rfile.read(length)
            try:
                value = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise ValueError("Malformed JSON request") from exc
            if not isinstance(value, dict):
                raise ValueError("JSON request must be an object")
            return value

        def _discard_rejected_body(self) -> None:
            """Drain a small rejected POST so TCP close does not reset its response."""
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self.close_connection = True
                return
            if not 0 <= length <= MAX_BODY:
                self.close_connection = True
                return
            previous_timeout = self.connection.gettimeout()
            try:
                self.connection.settimeout(2.0)
                body = self.rfile.read(length)
                if len(body) != length:
                    self.close_connection = True
            except (OSError, socket.timeout):
                self.close_connection = True
            finally:
                self.connection.settimeout(previous_timeout)

        def _session(self) -> tuple[str, str] | None:
            cookie = http.cookies.SimpleCookie()
            try:
                cookie.load(self.headers.get("Cookie", ""))
            except http.cookies.CookieError:
                return None
            morsel = cookie.get("flock_session")
            if morsel is None:
                return None
            with server._sessions_lock:
                current = server._sessions.get(morsel.value)
                if current is None:
                    return None
                csrf, expiry = current
                if expiry <= time.time():
                    server._sessions.pop(morsel.value, None)
                    with server._persona_lock:
                        server._persona_profiles.pop(morsel.value, None)
                        server._persona_previews.pop(morsel.value, None)
                    return None
                return morsel.value, csrf

        def _authorized(self, mutation: bool = False) -> bool:
            if not self._host_ok():
                self._json(HTTPStatus.BAD_REQUEST, {"error": "Host rejected"})
                return False
            if mutation and not self._origin_ok():
                self._json(HTTPStatus.FORBIDDEN, {"error": "Origin rejected"})
                return False
            session = self._session()
            if session is None:
                self._json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to the local desk"})
                return False
            if mutation and not hmac.compare_digest(self.headers.get("X-Flock-CSRF", ""), session[1]):
                self._json(HTTPStatus.FORBIDDEN, {"error": "CSRF check failed"})
                return False
            return True

        def _persona_post(self, body: dict[str, object]) -> None:
            """Import and preview persona text in RAM; save is a separate owner action."""
            session = self._session()
            if session is None:
                self._json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to the local desk"})
                return
            session_id = session[0]
            operation = self.path.removeprefix("/api/personas/")
            try:
                if operation == "demo":
                    if body:
                        raise personas.PersonaError("Synthetic demo takes no arguments")
                    profile = personas.synthetic_consensus_pack()
                    with server._persona_lock:
                        server._persona_profiles[session_id] = profile
                        server._persona_previews.pop(session_id, None)
                    self._json(200, {"profile": profile, "session_only": True, "active": False, "persisted": False})
                    return

                if operation == "clear":
                    if body:
                        raise personas.PersonaError("Clear takes no arguments")
                    with server._persona_lock:
                        server._persona_profiles.pop(session_id, None)
                        server._persona_previews.pop(session_id, None)
                    self._json(200, {"cleared": True, "persisted": False, "active": False})
                    return

                if operation == "import":
                    if set(body) != {"profile", "owner_reviewed"}:
                        raise personas.PersonaError("Import requires exactly profile and owner_reviewed")
                    if body["owner_reviewed"] is not True:
                        self._json(HTTPStatus.FORBIDDEN, {"error": "Confirm that this is owner-authored or owner-reviewed curated text"})
                        return
                    profile = personas.validate_profile(body["profile"])
                    with server._persona_lock:
                        server._persona_profiles[session_id] = profile
                        server._persona_previews.pop(session_id, None)
                    self._json(200, {"profile": profile, "session_only": True, "active": False, "persisted": False})
                    return

                if operation == "load":
                    if set(body) != {"profile_id"} or not isinstance(body["profile_id"], str):
                        raise personas.PersonaError("Load requires one saved profile id")
                    profile = personas.load_saved(server.persona_path, body["profile_id"])
                    with server._persona_lock:
                        server._persona_profiles[session_id] = profile
                        server._persona_previews.pop(session_id, None)
                    self._json(200, {"profile": profile, "session_only": True, "active": False, "persisted": True})
                    return

                if operation == "preview":
                    if set(body) != {"task", "include_private", "model_label"}:
                        raise personas.PersonaError("Preview requires task, include_private and model_label")
                    task, include_private, model_label = body["task"], body["include_private"], body["model_label"]
                    if not isinstance(task, str) or not isinstance(include_private, bool) or not isinstance(model_label, str):
                        raise personas.PersonaError("Preview fields have invalid types")
                    if len(model_label) > 200:
                        raise personas.PersonaError("Model label exceeds 200 characters")
                    with server._persona_lock:
                        profile = server._persona_profiles.get(session_id)
                    if profile is None:
                        self._json(HTTPStatus.CONFLICT, {"error": "Import a reviewed pack or load the synthetic example first"})
                        return
                    prompt, included = personas.build_prompt(profile, task, include_private=include_private)
                    profile_hash = personas.profile_digest(profile)
                    digest = hashlib.sha256((profile_hash + "\0" + model_label + "\0" + prompt).encode("utf-8")).hexdigest()
                    receipt = {
                        "scope": profile["scope"], "seat": profile["seat"], "included": included,
                        "model_label": model_label or "not selected (label only)", "model_label_is_payload": False,
                        "prompt_bytes": len(prompt.encode("utf-8")), "external_requests": 0,
                        "persisted": False, "active_on_jobs": False,
                    }
                    with server._persona_lock:
                        server._persona_previews[session_id] = {
                            "profile_digest": profile_hash, "digest": digest, "prompt": prompt,
                            "include_private": include_private, "task": task,
                        }
                    self._json(200, {"prompt": prompt, "digest": digest, "profile_digest": profile_hash, "receipt": receipt})
                    return

                if operation == "export":
                    if set(body) != {"profile_digest", "preview_digest", "format", "model"}:
                        raise personas.PersonaError("Export requires the exact preview digests, format and model")
                    profile_digest = body["profile_digest"]
                    preview_digest = body["preview_digest"]
                    output_format = body["format"]
                    model = body["model"]
                    if not all(isinstance(value, str) for value in (profile_digest, preview_digest, output_format, model)):
                        raise personas.PersonaError("Export fields must be text")
                    with server._persona_lock:
                        preview = server._persona_previews.get(session_id)
                        profile = server._persona_profiles.get(session_id)
                    if (preview is None or profile is None or preview["profile_digest"] != profile_digest
                            or preview["digest"] != preview_digest or personas.profile_digest(profile) != profile_digest):
                        raise personas.PersonaError("Export refused because the profile or preview changed")
                    if output_format == "txt":
                        content, filename = str(preview["prompt"]), "flock-persona-prompt.txt"
                    elif output_format == "modelfile":
                        content = personas.build_modelfile(profile, model, include_private=bool(preview["include_private"]))
                        filename = "Modelfile"
                    else:
                        raise personas.PersonaError("format must be txt or modelfile")
                    self._send(200, content.encode("utf-8"), "text/plain; charset=utf-8", {"Content-Disposition": f'attachment; filename="{filename}"'})
                    return

                if operation == "save":
                    if set(body) != {"profile_digest", "confirm_review"} or body["confirm_review"] is not True:
                        self._json(HTTPStatus.FORBIDDEN, {"error": "Saving requires an explicit reviewed-profile confirmation"})
                        return
                    if not isinstance(body["profile_digest"], str):
                        raise personas.PersonaError("profile_digest must be text")
                    with server._persona_lock:
                        profile = server._persona_profiles.get(session_id)
                        preview = server._persona_previews.get(session_id)
                    if profile is None or preview is None or preview["profile_digest"] != body["profile_digest"] or personas.profile_digest(profile) != body["profile_digest"]:
                        raise personas.PersonaError("Save refused because this exact profile has not been previewed")
                    saved = personas.save_profile(server.persona_path, profile)
                    self._json(200, {"saved": saved, "persisted": True, "active": False})
                    return

                if operation == "remove":
                    if set(body) != {"profile_id", "confirm_remove"} or body["confirm_remove"] is not True or not isinstance(body["profile_id"], str):
                        self._json(HTTPStatus.FORBIDDEN, {"error": "Removal requires an explicit confirmation and saved profile id"})
                        return
                    personas.remove_saved(server.persona_path, body["profile_id"])
                    self._json(200, {"removed": True})
                    return

                self._json(HTTPStatus.NOT_FOUND, {"error": "Unknown persona operation"})
            except personas.PersonaError as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except (OSError, ValueError) as exc:
                self._json(HTTPStatus.CONFLICT, {"error": f"Persona operation failed: {type(exc).__name__}"})

        def do_GET(self) -> None:  # noqa: N802
            if not self._host_ok():
                self._json(HTTPStatus.BAD_REQUEST, {"error": "Host rejected"})
                return
            parsed = urlparse(self.path)
            if parsed.path == "/" or parsed.path in {"/app.css", "/app.js"}:
                name = {"/": "index.html", "/app.css": "app.css", "/app.js": "app.js"}[parsed.path]
                path = ASSET_DIR / name
                try:
                    payload = path.read_bytes()
                except OSError:
                    self._json(HTTPStatus.NOT_FOUND, {"error": "Local interface file missing"})
                    return
                content_type = "text/html; charset=utf-8" if name.endswith(".html") else ("text/css; charset=utf-8" if name.endswith(".css") else "text/javascript; charset=utf-8")
                self._send(200, payload, content_type)
                return
            if parsed.path == "/api/session":
                session = self._session()
                if not self._host_ok() or session is None:
                    self._json(HTTPStatus.UNAUTHORIZED, {"authenticated": False})
                else:
                    self._json(200, {"authenticated": True, "csrf": session[1], "cpu_validation": server.cpu_validation, "access_scope": "loopback" if server.tailscale_host is None else f"loopback and {server.tailscale_host}; revoke devices in Tailscale admin"})
                return
            if not self._authorized():
                return
            if parsed.path == "/api/jobs":
                con = db.connect(server.database)
                try:
                    rows = con.execute("SELECT id,project,goal,state,revision,created_at,reason,next_action,model,route,adapter_key,result FROM jobs ORDER BY id DESC LIMIT 100").fetchall()
                    self._json(200, {"jobs": [{**dict(row), "provider": admission.provider_label_for_key(row["adapter_key"])} for row in rows]})
                finally:
                    con.close()
                return
            if parsed.path.startswith("/api/events/"):
                try:
                    job_id = int(parsed.path.rsplit("/", 1)[1])
                    after = int(parse_qs(parsed.query).get("after", ["0"])[0])
                    if job_id < 1 or after < 0:
                        raise ValueError
                except ValueError:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "Invalid event cursor"})
                    return
                con = db.connect(server.database)
                try:
                    rows = con.execute("SELECT sequence,kind,safe_summary,time FROM events WHERE job=? AND sequence>? ORDER BY sequence LIMIT 200", (job_id, after)).fetchall()
                    self._json(200, {"events": [dict(row) for row in rows]})
                finally:
                    con.close()
                return
            if parsed.path == "/api/memory":
                project = parse_qs(parsed.query).get("project", [""])[0]
                con = db.connect(server.database)
                try:
                    exists = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='memory_nodes'").fetchone()
                    if not exists:
                        self._json(200, {"project": project, "nodes": []})
                        return
                    if project:
                        rows = con.execute("SELECT id,kind,content,status,sensitivity,source_path,origin_hash,quote_start,quote_end,updated_at FROM memory_nodes WHERE project=? AND sensitivity='ordinary' ORDER BY updated_at DESC LIMIT 100", (project,)).fetchall()
                        self._json(200, {"project": project, "nodes": [dict(row) for row in rows]})
                    else:
                        projects = [row[0] for row in con.execute("SELECT DISTINCT project FROM memory_nodes WHERE sensitivity='ordinary' ORDER BY project")]
                        self._json(200, {"projects": projects, "nodes": []})
                finally:
                    con.close()
                return
            if parsed.path == "/api/machines":
                gpu = "unknown"
                command = shutil.which("nvidia-smi")
                if command:
                    try:
                        result = subprocess.run([command, "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader"], capture_output=True, text=True, timeout=3, check=True)
                        gpu = result.stdout.strip() or "unknown"
                    except (OSError, subprocess.SubprocessError):
                        pass
                self._json(200, {"system": os.name, "architecture": llama_cpp.host_architecture(), "cpu_cores": os.cpu_count(), "cpu_features": llama_cpp.cpu_features(), "available_ram_bytes": llama_cpp.available_ram_bytes(), "gpu": gpu, "remote_peers": "not connected", "model_calls_on_idle": 0})
                return
            if parsed.path == "/api/privacy":
                self._json(200, studio.privacy_preflight())
                return
            if parsed.path == "/api/connections":
                self._json(200, {"providers": [{"provider": card.provider.value, "state": card.state.value,
                    "destination": card.destination, "route": card.route, "next_action": card.next_action,
                    "automated_inference": card.automated_inference, "spend_eligible": card.spend_eligible}
                    for card in server.connections.cards()]})
                return
            if parsed.path == "/api/model-routes":
                try:
                    models = server.model_adapter.list_models()
                    locality = "loopback_cpu" if server.cpu_validation else (
                        "simulated_fixture" if server.model_adapter.adapter_key == "test_fixture_http" else "unverified")
                    self._json(200, {"default": {"host_id": server.host_id, "host": server.host_label, "provider": server.model_adapter.provider_label, "locality": locality},
                        "models": [{"name": model.name, "size_bytes": model.size, "digest": model.digest} for model in models],
                        "routes": [(connections.NamedModelRoute(server.host_id, server.host_label, server.model_adapter.provider_label, model.name, locality)
                                    if server.cpu_validation else connections.NamedModelRoute.local_msi(model.name)).__dict__ for model in models],
                        "available": True, "cloud": {"provider": "OpenAI API", "destination": "api.openai.com", "state": "manual_only", "spend_eligible": False}})
                except ModelError as exc:
                    locality = "loopback_cpu" if server.cpu_validation else (
                        "simulated_fixture" if server.model_adapter.adapter_key == "test_fixture_http" else "unverified")
                    self._json(200, {"default": {"host_id": server.host_id, "host": server.host_label, "provider": server.model_adapter.provider_label, "locality": locality},
                        "models": [], "routes": [], "available": False, "reason": str(exc),
                        "cloud": {"provider": "OpenAI API", "destination": "api.openai.com", "state": "manual_only", "spend_eligible": False}})
                return
            if parsed.path == "/api/personas/seats":
                self._json(200, {"seats": personas.seat_catalog(), "active": False})
                return
            if parsed.path == "/api/personas/saved":
                try:
                    self._json(200, {"profiles": personas.list_saved(server.persona_path)})
                except personas.PersonaError as exc:
                    self._json(HTTPStatus.CONFLICT, {"error": str(exc)})
                return
            if parsed.path == "/api/finish":
                project = parse_qs(parsed.query).get("project", [None])[0]
                self._json(200, finish.finish_card(server.database, project))
                return
            if parsed.path == "/api/changes":
                con = db.connect(server.database)
                try:
                    exists = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='agent_runs'").fetchone()
                    rows = con.execute("SELECT id,project,goal,state,best_diff,stop_reason,next_action,created_at FROM agent_runs ORDER BY created_at DESC LIMIT 50").fetchall() if exists else []
                    self._json(200, {"changes": [dict(row) for row in rows]})
                finally:
                    con.close()
                return
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            if not self._host_ok() or not self._origin_ok():
                self._discard_rejected_body()
                self._json(HTTPStatus.FORBIDDEN, {"error": "Host or Origin rejected"})
                return
            try:
                body = self._body()
            except ValueError as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            if self.path == "/api/login":
                if set(body) != {"token"}:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "Login accepts only the access code"})
                    return
                token = body.get("token")
                with server._sessions_lock:
                    expected = server.access_token
                    if not isinstance(token, str) or expected is None or not hmac.compare_digest(token, expected):
                        self._json(HTTPStatus.UNAUTHORIZED, {"error": "Access code is incorrect"})
                        return
                    server.access_token = None
                session_id = secrets.token_urlsafe(32)
                csrf = secrets.token_urlsafe(24)
                with server._sessions_lock:
                    server._sessions[session_id] = (csrf, time.time() + 6 * 60 * 60)
                self._json(200, {"authenticated": True, "csrf": csrf}, {"Set-Cookie": f"flock_session={session_id}; HttpOnly; SameSite=Strict; Path=/; Max-Age=21600"})
                return
            if not self._authorized(mutation=True):
                return
            if self.path.startswith("/api/personas/"):
                self._persona_post(body)
                return
            if self.path == "/api/tasks":
                if set(body) != {"provider", "host_id", "model", "project", "goal", "sensitivity"}:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "A task needs exactly provider, host, model, project, goal and sensitivity"})
                    return
                sensitivity = body.get("sensitivity")
                if not isinstance(sensitivity, str) or sensitivity not in {"ordinary", "sensitive"}:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "Sensitivity must be explicitly ordinary or sensitive"})
                    return
                if sensitivity != "ordinary":
                    self._json(HTTPStatus.FORBIDDEN, {"error": "Sensitive/private jobs cannot use the durable desk route while model locality and private isolation are unverified"})
                    return
                if body.get("provider") != "local" or body.get("host_id") != server.host_id:
                    self._json(HTTPStatus.FORBIDDEN, {"error": "Only the named local route can start a durable job; cloud routes are preview-only"})
                    return
                model, project, goal = body.get("model"), body.get("project"), body.get("goal")
                if not all(isinstance(value, str) for value in (model, project, goal)) or not model.strip() or not project.strip() or not goal.strip():
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "Model, project and goal are required text"})
                    return
                if len(model) > 200 or len(project) > 120 or len(goal) > 10_000:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "Model, project or goal exceeds its size limit"})
                    return
                try:
                    installed = {item.name for item in server.model_adapter.list_models()}
                except ModelError as exc:
                    self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": f"Local model route unavailable: {exc}"})
                    return
                if model not in installed:
                    self._json(HTTPStatus.CONFLICT, {"error": "That exact model is not reported as installed by the selected local route; no pull was attempted"})
                    return
                if not server._job_lock.acquire(blocking=False):
                    self._json(HTTPStatus.CONFLICT, {"error": "A local job is already running. Wait or stop it before starting another."})
                    return
                try:
                    con = db.connect(server.database)
                    try:
                        job_id = db.create_job(con, project, goal, model, adapter_key=server.model_adapter.adapter_key)
                    finally:
                        con.close()
                    def start_local() -> None:
                        try:
                            run_job(server.database, job_id, model_adapter=server.model_adapter)
                        except Exception:
                            pass  # The durable job row records a safe state and next action.
                        finally:
                            server._job_lock.release()
                            with server._job_threads_lock:
                                server._job_threads.discard(threading.current_thread())
                    worker = threading.Thread(target=start_local, name=f"flock-task-{job_id}", daemon=True)
                    with server._job_threads_lock:
                        server._job_threads.add(worker)
                    worker.start()
                except (OSError, ValueError, sqlite3.Error) as exc:
                    server._job_lock.release()
                    self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"Task was not started: {type(exc).__name__}"})
                    return
                self._json(HTTPStatus.ACCEPTED, {"accepted": True, "job": job_id, "host": server.host_label, "provider": server.model_adapter.provider_label, "model": model, "adapter_key": server.model_adapter.adapter_key})
                return
            if self.path.startswith("/api/openai/"):
                if server.cpu_validation:
                    self._json(HTTPStatus.FORBIDDEN, {"error": "External inference is disabled in the CPU validation build"})
                    return
                operation = self.path.rsplit("/", 1)[-1]
                if operation == "cancel":
                    if set(body) != {"approval_id"} or not isinstance(body.get("approval_id"), str):
                        self._json(HTTPStatus.BAD_REQUEST, {"error": "Cancel requires only the route approval id"})
                        return
                    server.openai_routes.cancel(body["approval_id"])
                    self._json(200, {"cancelled": True})
                    return
                required = {"model", "objective", "approved_context", "private"}
                if operation in {"preview", "approve", "send"}:
                    extra = {"digest"} if operation == "approve" else ({"approval_id", "digest"} if operation == "send" else set())
                    if set(body) != required | extra:
                        self._json(HTTPStatus.BAD_REQUEST, {"error": "OpenAI route requests accept only model, objective, approved context, privacy scope and the required approval fields"})
                        return
                    context, private = body.get("approved_context"), body.get("private")
                    if not isinstance(context, list) or any(not isinstance(item, str) for item in context) or not isinstance(private, bool):
                        self._json(HTTPStatus.BAD_REQUEST, {"error": "Approved context must be a list of text and private must be a boolean"})
                        return
                    try:
                        prepared = server.openai_routes.prepare(body.get("model"), body.get("objective"), tuple(context), private=private)
                        if operation == "preview":
                            self._json(200, {"provider": prepared.provider, "host": prepared.host, "model": prepared.model, "digest": prepared.digest,
                                "payload": prepared.payload, "payload_bytes": len(json.dumps(prepared.payload, ensure_ascii=False).encode("utf-8")),
                                "external_requests": 0, "estimated_cost": "unknown; no request sent"})
                            return
                        if operation == "approve":
                            approval_id, expires_at = server.openai_routes.approve(prepared, body.get("digest"))
                            self._json(200, {"approval_id": approval_id, "digest": prepared.digest, "provider": prepared.provider, "host": prepared.host, "model": prepared.model, "expires_at": expires_at})
                            return
                        if not isinstance(body.get("digest"), str) or not hmac.compare_digest(body["digest"], prepared.digest):
                            raise PermissionError("Approved provider, model or payload changed; preview again")
                        server.openai_routes.dispatch(prepared, body.get("approval_id"))
                    except PermissionError as exc:
                        self._json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                        return
                    except (ValueError, TypeError) as exc:
                        self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                        return
                self._json(HTTPStatus.NOT_FOUND, {"error": "Unknown OpenAI route operation"})
                return
            if self.path.startswith("/api/handover/"):
                try:
                    operation = self.path.rsplit("/", 1)[-1]
                    if operation == "cancel":
                        if set(body) != {"approval_id"}:
                            raise ValueError("Cancel requires only the approval id")
                        approval_id = body.get("approval_id")
                        session = self._session()
                        with server._handover_lock:
                            stored = server._handover_approvals.get(approval_id) if isinstance(approval_id, str) else None
                            if stored and session and stored[0] == session[0]:
                                server.connections.cancel_consent(stored[1])
                                server._handover_approvals.pop(approval_id, None)
                        self._json(200, {"cancelled": True})
                        return
                    packet = _packet_from_body(body)
                    if operation == "preview":
                        self._json(200, {"text": server.connections.adapters[connections.Provider.CHATGPT].prepare(packet), "digest": packet.digest})
                        return
                    if operation == "approve":
                        destination = connections.Provider(body.get("provider", ""))
                        expected_digest = body.get("digest")
                        if not isinstance(expected_digest, str) or not hmac.compare_digest(expected_digest, packet.digest):
                            raise ValueError("Preview digest changed; preview the packet again")
                        approval = server.connections.consent(packet, destination)
                        session = self._session()
                        if session is None:
                            self._json(401, {"error": "Session expired"})
                            return
                        with server._handover_lock:
                            server._handover_approvals[approval.digest] = (session[0], approval)
                        self._json(200, {"approval_id": approval.digest, "expires_at": approval.expires_at,
                            "provider": destination.value, "digest": packet.digest})
                        return
                    if operation == "prepare":
                        approval_id = body.get("approval_id")
                        if not isinstance(approval_id, str):
                            raise ValueError("Approval is required")
                        session = self._session()
                        with server._handover_lock:
                            stored = server._handover_approvals.get(approval_id)
                            if stored is None or session is None or stored[0] != session[0]:
                                raise PermissionError("Approval is missing, expired or belongs to another session")
                            _, approval = stored
                            text, homepage = server.connections.prepare_manual(packet, approval)
                            server._handover_approvals.pop(approval_id, None)
                        self._json(200, {"text": text, "homepage": homepage, "provider": approval.destination.value,
                            "origin": "manual_handover_preview", "bytes": len(text.encode("utf-8")), "estimated_cost": "unknown; manual transfer has no Flock API charge"})
                        return
                    self._json(404, {"error": "Unknown handover action"})
                    return
                except (ValueError, PermissionError, KeyError) as exc:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
            if self.path == "/api/logout":
                if body:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "Logout takes no arguments"})
                    return
                session = self._session()
                if session:
                    with server._sessions_lock:
                        server._sessions.pop(session[0], None)
                    with server._persona_lock:
                        server._persona_profiles.pop(session[0], None)
                        server._persona_previews.pop(session[0], None)
                    with server._handover_lock:
                        for approval_id, (owner, approval) in list(server._handover_approvals.items()):
                            if owner == session[0]:
                                server.connections.cancel_consent(approval)
                                server._handover_approvals.pop(approval_id, None)
                self._json(200, {"authenticated": False}, {"Set-Cookie": "flock_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"})
                return
            if self.path == "/api/finish/preferences":
                if set(body) != {"action", "project"}:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "Finish preference requires only action and project"})
                    return
                try:
                    result = finish.set_preference(server.database, body.get("action"), body.get("project"))
                except ValueError as exc:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                self._json(200, result)
                return
            pieces = self.path.strip("/").split("/")
            if len(pieces) == 4 and pieces[0:2] == ["api", "jobs"] and pieces[3] in {"resume", "cancel"}:
                if body:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "Job resume and cancel take no arguments"})
                    return
                try:
                    job_id = int(pieces[2])
                    if job_id < 1:
                        raise ValueError
                except ValueError:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "Invalid job id"})
                    return
                if pieces[3] == "cancel":
                    try:
                        self._json(200, {"result": cancel(server.database, job_id)})
                    except (ValueError, JobBusy) as exc:
                        self._json(HTTPStatus.CONFLICT, {"error": str(exc)})
                    return
                if not server._job_lock.acquire(blocking=False):
                    self._json(HTTPStatus.CONFLICT, {"error": "A local job is already running. Wait or stop it before resuming another."})
                    return
                def work() -> None:
                    try:
                        run_job(server.database, job_id, model_adapter=server.model_adapter)
                    except Exception:
                        # Job details and safe state are written by the durable runner.
                        pass
                    finally:
                        server._job_lock.release()
                        with server._job_threads_lock:
                            server._job_threads.discard(threading.current_thread())
                worker = threading.Thread(target=work, name=f"flock-resume-{job_id}", daemon=True)
                with server._job_threads_lock:
                    server._job_threads.add(worker)
                worker.start()
                self._json(HTTPStatus.ACCEPTED, {"accepted": True, "job": job_id})
                return
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    return Handler


def serve(port: int = 8765, data_dir: Path | str | None = None, tailscale_host: str | None = None,
          *, model_adapter: admission.LocalModelAdmission | None = None) -> None:
    if not 1024 <= port <= 65535:
        raise ValueError("Port must be between 1024 and 65535")
    server = DeskServer(port, data_dir, tailscale_host=tailscale_host, model_adapter=model_adapter)
    print(f"Flock desk: http://127.0.0.1:{server.port}/", flush=True)
    print(f"One-session access code: {server.access_token}", flush=True)
    if server.tailscale_host:
        print(f"Opt-in tailnet URL: https://{server.tailscale_host}/", flush=True)
        print(f"To enable Tailscale HTTPS sharing in another terminal: tailscale serve --https=443 http://127.0.0.1:{server.port}", flush=True)
        print("The command above changes Tailscale Serve configuration. Revoke devices in Tailscale admin; Private Studio remains unavailable.", flush=True)
    else:
        print("Loopback only. Tailscale, peers, cloud routes and Private Studio are unavailable in this build.", flush=True)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        if server.cpu_validation:
            with server._job_threads_lock:
                jobs = list(server._job_threads)
            for job in jobs:
                job.join(45)
