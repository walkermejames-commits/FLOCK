"""Opt-in, synthetic Windows CPU validation. With a pinned kit and disposable Desk data."""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import os
import shutil
import http.client
import json
import socket
import secrets
import subprocess
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from flock_app import admission, db, llama_cpp, web
from flock_app.runner import Cancelled, ModelError, ModelInfo

ALIAS = "qwen3-1.7b-cpu"
ARCHIVE_HASH = "cf5598ee5e3a2fcd4af29771c1c87f5ecb9f7f1ea46f8dfcb5a67cf2478eb507"
MODEL_HASH = "d2387ca2dbfee2ffabce7120d3770dadca0b293052bc2f0e138fdc940d9bc7b5"


class CpuValidationAdapter:
    adapter_key = "desk_cpu_validation"
    provider_label = admission.provider_label_for_key(adapter_key)

    def __init__(self, child, port, size, api_key):
        self.child, self.port, self.size = child, port, size
        self.api_key = api_key

    def list_models(self):
        if self.child.poll() is not None:
            raise ModelError("Local CPU runtime stopped; no fallback")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
        try:
            conn.request("GET", "/v1/models", headers={"Authorization": f"Bearer {self.api_key}"})
            response = conn.getresponse()
            payload = json.loads(response.read(65_536))
            if response.status != 200 or not any(entry.get("id") == ALIAS for entry in payload.get("data", [])):
                raise ModelError("Pinned CPU model not ready; no fallback")
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise ModelError("Local CPU runtime unavailable; no fallback") from exc
        finally:
            conn.close()
        return [ModelInfo(ALIAS, self.size, MODEL_HASH)]

    def generate(self, goal, model, cancel=None, *, idempotency_key=None):
        if cancel and cancel():
            raise Cancelled("Cancelled before local inference")
        if model != ALIAS:
            raise ModelError("Unapproved local CPU model")
        self.list_models()
        try:
            return llama_cpp.chat(self.port, model, goal, cancel, timeout=40, max_tokens=96, api_key=self.api_key)["answer"]
        except (ValueError, OSError, http.client.HTTPException) as exc:
            if cancel and cancel():
                raise Cancelled("Local CPU request cancelled") from exc
            raise ModelError("Local CPU generation did not complete; no fallback") from exc


def cpu_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def smoke(desk, *, stopped_probe=False, environment="host, isolation not verified"):
    origin = f"http://127.0.0.1:{desk.port}"
    cookie, csrf = "", ""

    def call(path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", desk.port, timeout=4)
        try:
            conn.request("POST" if body is not None else "GET", path,
                         json.dumps(body) if body is not None else None,
                         {"Origin": origin, "Cookie": cookie, "X-Flock-CSRF": csrf, "Content-Type": "application/json"})
            response = conn.getresponse()
            return response.status, response.getheader("Set-Cookie"), json.loads(response.read(128_000))
        finally:
            conn.close()

    status, cookie_header, signed_in = call("/api/login", {"token": desk.access_token})
    require(status == 200, "Desk login failed")
    cookie, csrf = cookie_header.split(";", 1)[0], signed_in["csrf"]
    status, _, routes = call("/api/model-routes")
    require(status == 200 and routes["available"] and routes["default"]["host_id"] == "this_cpu", "CPU route not exposed")
    task = {"provider": "local", "host_id": "this_cpu", "model": ALIAS, "project": "Synthetic CPU canary",
            "goal": "Reply with just the digit that is the sum of two and two. /no_think", "sensitivity": "ordinary"}
    require(call("/api/tasks", {**task, "host_id": "msi"})[0] == 403, "Wrong device was not refused")
    require(call("/api/tasks", {**task, "model": "missing"})[0] == 409, "Unknown model was not refused")
    require(call("/api/tasks", {**task, "sensitivity": "sensitive"})[0] == 403, "Sensitive job was not refused")
    require(call("/api/openai/preview", {})[0] == 403, "External route was not refused")
    status, _, receipt = call("/api/tasks", task)
    require(status == 202 and receipt["adapter_key"] == "desk_cpu_validation", "CPU job not accepted")
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        with contextlib.closing(db.connect(desk.database)) as con:
            row = con.execute("SELECT state,result,adapter_key FROM jobs WHERE id=?", (receipt["job"],)).fetchone()
        if row and row["state"] == "done":
            require(row["result"].strip().rstrip(".") == "4", f"CPU canary wrong: {row['result']!r}")
            require(row["adapter_key"] == "desk_cpu_validation", "Wrong persisted route")
            if stopped_probe:
                child = desk.model_adapter.child
                child.terminate()
                child.wait(timeout=5)
                status, _, unavailable = call("/api/model-routes")
                require(status == 200 and not unavailable["available"] and not unavailable["models"],
                        "Stopped runtime still advertised a model")
                status, _, refused = call("/api/tasks", task)
                require(status == 503 and "no fallback" in refused.get("error", ""),
                        "Desk did not fail shut after runtime stopped")
                with contextlib.closing(db.connect(desk.database)) as con:
                    require(con.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1,
                            "Stopped-runtime request created a second job")
            print(json.dumps({"result": row["result"].strip(), "route": receipt["adapter_key"], "model": receipt["model"],
                              "negative_checks": 5 if stopped_probe else 4, "environment": environment, "stopped_runtime_refused": stopped_probe}), flush=True)
            return
        if row and row["state"] in {"blocked", "failed", "cancelled", "error"}:
            raise RuntimeError(f"CPU job ended as {row['state']}")
        time.sleep(0.1)
    raise RuntimeError("CPU job did not complete before test deadline")


VC_HASHES = {
    "msvcp140.dll": "7c26614e1d733892c2deac7e245ce115504b1d80592dd0a01b08e3e5a55f89ca",
    "vcruntime140.dll": "d1f4225df2cd877dbf130d5668a021dce3f94118455ff5ec952061c30afc9ce7",
    "vcruntime140_1.dll": "a7146c08f89fe5b04541ab507cdb59ff7b44534d4ba3c668a426c6450a03434e",
}


def verify_guest():
    require(os.name == "nt" and os.environ.get("USERNAME", "").lower() == "wdagutilityaccount",
            "Expected a fresh Windows Sandbox account")
    routes = subprocess.check_output(["powershell.exe", "-NoProfile", "-Command",
        "$ErrorActionPreference='Stop'; @(Get-NetRoute | Where-Object {$_.DestinationPrefix -in @('0.0.0.0/0','::/0')}).Count"],
        text=True, timeout=20)
    require(routes.strip() == "0", "Guest has a default network route; did not start runtime")
    print(json.dumps({"guest_no_default_route": True, "guest": "Windows Sandbox"}), flush=True)


def require_runtime(exe, expect_missing):
    # Suppress Windows loader dialogs for this one diagnostic child.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None
    old = kernel.SetErrorMode(0x8003) if kernel else None
    try:
        child = subprocess.run([str(exe), "--version"], cwd=exe.parent,
                               capture_output=True, timeout=12)
    finally:
        if kernel:
            kernel.SetErrorMode(old)
    result = child.returncode & 0xFFFFFFFF
    if expect_missing:
        require(result == 0xC0000135, f"Missing-runtime negative control expected 0xC0000135, got 0x{result:08X}")
        print(json.dumps({"missing_runtime_rejected": True, "exit": "0xC0000135",
                          "desk_started": False}), flush=True)
    else:
        require(result == 0, f"Visual C++/llama prerequisite check failed (0x{result:08X}); use the approved Windows runtime")
        print(json.dumps({"runtime_prerequisite_passed": True}), flush=True)


def main(kit, exercise=None, *, app_local_vc=None, verify_sandbox=False, test_missing_runtime=False, preflight_only=False):
    archive = kit / "llama-b13397-bin-win-cpu-x64.zip"
    model = kit / "Qwen3-1.7B-Q4_K_M.gguf"
    require(llama_cpp._sha256(archive) == ARCHIVE_HASH and llama_cpp._sha256(model) == MODEL_HASH,
            "Kit runtime or model digest mismatch")
    if verify_sandbox:
        verify_guest()
    require(not test_missing_runtime or (verify_sandbox and app_local_vc is not None),
            "Missing-runtime probe is only for fresh Sandbox plus approved app-local libraries")
    with tempfile.TemporaryDirectory(prefix="flock-cpu-validation-") as temporary:
        root = Path(temporary)
        runtime = root.resolve(strict=True) / "runtime"
        with zipfile.ZipFile(archive) as zf:
            for item in zf.infolist():
                require((runtime / item.filename).resolve().is_relative_to(runtime), "Unsafe kit path")
            zf.extractall(runtime)
        candidates = list(runtime.rglob("llama-server.exe"))
        require(len(candidates) == 1, "Expected one named CPU server")
        exe = candidates[0]
        if test_missing_runtime:
            require_runtime(exe, True)
        if app_local_vc is not None:
            for name, digest in VC_HASHES.items():
                dep = app_local_vc / name
                require(dep.is_file() and not dep.is_symlink() and llama_cpp._sha256(dep) == digest,
                        f"Unapproved or missing app-local Visual C++ dependency: {name}")
                with dep.open("rb") as source, (exe.parent / name).open("xb") as destination:
                    shutil.copyfileobj(source, destination)
        llama_cpp.require_windows_cpu_prerequisite(exe)
        print(json.dumps({"runtime_prerequisite_passed": True}), flush=True)
        if preflight_only:
            return
        port = cpu_port()
        api_key = secrets.token_urlsafe(32)
        key_file = root / "runtime-key.txt"
        key_file.write_text(api_key + "\n", encoding="ascii")
        child = llama_cpp.launch_cpu_server(candidates[0], model, required_isa="avx", threads=2,
                                           context=1024, port=port, model_alias=ALIAS, api_key_file=key_file)
        try:
            adapter = CpuValidationAdapter(child, port, model.stat().st_size, api_key)
            for _ in range(40):
                try:
                    adapter.list_models()
                    break
                except ModelError:
                    status = child.poll()
                    if status is not None:
                        raise RuntimeError(f"Pinned CPU runtime exited: 0x{status & 0xFFFFFFFF:08X}")
                    time.sleep(.25)
            else:
                raise RuntimeError("Pinned CPU runtime did not become ready")
            if exercise is not None:
                return exercise(adapter, root)
            with web.DeskServer(0, root / "desk", model_adapter=adapter) as desk:
                worker = threading.Thread(target=desk.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
                worker.start()
                try:
                    smoke(desk, stopped_probe=True, environment=("Windows Sandbox; no default route" if verify_sandbox else "host, isolation not verified"))
                finally:
                    desk.shutdown()
                    worker.join(2)
                    with desk._job_threads_lock:
                        jobs = list(desk._job_threads)
                    for job in jobs:
                        job.join(45)
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    parser.add_argument("--desk-port", type=int, help="Open interactive loopback Desk with disposable data")
    parser.add_argument("--app-local-vc", type=Path, help="Private allowlisted, hash-pinned dependency directory")
    parser.add_argument("--verify-sandbox", action="store_true")
    parser.add_argument("--test-missing-runtime", action="store_true")
    parser.add_argument("--preflight-only", action="store_true", help="Verify inputs and native runtime without starting Desk")
    opts = parser.parse_args()
    if opts.desk_port is not None and (
        not 1024 <= opts.desk_port <= 65535 or opts.preflight_only or opts.test_missing_runtime
    ):
        parser.error("--desk-port requires port 1024-65535 and cannot be combined with preflight or negative-control modes")

    def interactive_desk(adapter, root):
        web.serve(opts.desk_port, root / "desk", model_adapter=adapter)

    try:
        main(opts.kit.resolve(strict=True), exercise=interactive_desk if opts.desk_port is not None else None,
             app_local_vc=opts.app_local_vc, verify_sandbox=opts.verify_sandbox,
             test_missing_runtime=opts.test_missing_runtime, preflight_only=opts.preflight_only)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(2, f"CPU Desk did not start or complete: {exc}\n")
