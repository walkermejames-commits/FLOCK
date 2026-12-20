"""Explicit local llama.cpp runtime inspection and measured worker routing."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import platform
import struct
import subprocess
import time
from pathlib import Path
from typing import Any, Callable


SUPPORTED_ISA = {"sse2", "avx", "avx2", "avx512f"}
WINDOWS_FEATURES = {"sse2": 10, "avx": 39, "avx2": 40}
MACHINES = {0x014C: "x86", 0x8664: "x86_64", 0xAA64: "aarch64"}


class RuntimeError(ValueError):
    pass


def available_ram_bytes() -> int | None:
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            class Status(ctypes.Structure):
                _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD), ("total_phys", ctypes.c_ulonglong), ("avail_phys", ctypes.c_ulonglong), ("total_page", ctypes.c_ulonglong), ("avail_page", ctypes.c_ulonglong), ("total_virtual", ctypes.c_ulonglong), ("avail_virtual", ctypes.c_ulonglong), ("avail_extended", ctypes.c_ulonglong)]
            status = Status()
            status.length = ctypes.sizeof(status)
            return int(status.avail_phys) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else None
        except (AttributeError, OSError):
            return None
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def host_architecture() -> str:
    arch = platform.machine().lower()
    return {"amd64": "x86_64", "x64": "x86_64", "arm64": "aarch64", "i386": "x86", "i686": "x86"}.get(arch, arch)


def binary_architecture(path: Path | str) -> str:
    """Read PE/ELF headers without executing the configured binary."""
    file_path = Path(path).resolve(strict=True)
    with file_path.open("rb") as stream:
        header = stream.read(64)
        if header[:2] == b"MZ":
            if len(header) < 64:
                raise RuntimeError("Truncated PE header")
            offset = struct.unpack_from("<I", header, 0x3C)[0]
            stream.seek(offset)
            pe = stream.read(6)
            if len(pe) != 6 or pe[:4] != b"PE\0\0":
                raise RuntimeError("Malformed PE header")
            machine = struct.unpack_from("<H", pe, 4)[0]
            if machine not in MACHINES:
                raise RuntimeError(f"Unsupported PE machine type 0x{machine:04x}")
            return MACHINES[machine]
        if header[:4] == b"\x7fELF":
            if len(header) < 20 or header[5] not in (1, 2):
                raise RuntimeError("Malformed ELF header")
            endian = "<" if header[5] == 1 else ">"
            machine = struct.unpack_from(endian + "H", header, 18)[0]
            return {3: "x86", 62: "x86_64", 183: "aarch64"}.get(machine, f"elf-machine-{machine}")
    raise RuntimeError("Runtime must be a PE or ELF executable")


def cpu_features() -> dict[str, bool | None]:
    """Report OS-enabled ISA flags; unknown stays unknown and blocks launch."""
    if os.name == "nt":
        try:
            import ctypes
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.IsProcessorFeaturePresent.argtypes = [ctypes.c_uint]
            kernel.IsProcessorFeaturePresent.restype = ctypes.c_bool
            return {name: bool(kernel.IsProcessorFeaturePresent(code)) for name, code in WINDOWS_FEATURES.items()}
        except (AttributeError, OSError):
            return {name: None for name in WINDOWS_FEATURES}
    try:
        text = Path("/proc/cpuinfo").read_text(encoding="ascii", errors="ignore").lower()
    except OSError:
        return {name: None for name in SUPPORTED_ISA}
    flags_line = next((line.split(":", 1)[1] for line in text.splitlines() if line.startswith(("flags", "features")) and ":" in line), None)
    if flags_line is None:
        return {name: None for name in SUPPORTED_ISA}
    flags = set(flags_line.split())
    return {"sse2": "sse2" in flags, "avx": "avx" in flags and "xsave" in flags, "avx2": "avx2" in flags and "avx" in flags and "xsave" in flags, "avx512f": "avx512f" in flags and "xsave" in flags}


def _sha256(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            sha.update(chunk)
    return sha.hexdigest()


def inspect_runtime(binary: Path | str, required_isa: str | None) -> dict[str, Any]:
    path = Path(binary).resolve(strict=True)
    if not path.is_file():
        raise RuntimeError("Runtime path must be a regular file")
    if required_isa is not None and required_isa not in SUPPORTED_ISA:
        raise RuntimeError(f"Required ISA must be one of {', '.join(sorted(SUPPORTED_ISA))}")
    arch = binary_architecture(path)
    features = cpu_features()
    isa_state: bool | None = features.get(required_isa) if required_isa else None
    can_launch = arch == host_architecture() and required_isa is not None and isa_state is True
    blockers = []
    if arch != host_architecture():
        blockers.append(f"binary architecture {arch} does not match host {host_architecture()}")
    if required_isa is None:
        blockers.append("runtime ISA requirement is unspecified")
    elif isa_state is not True:
        blockers.append(f"required CPU feature {required_isa} is {'unavailable' if isa_state is False else 'unknown'}")
    return {"path": str(path), "sha256": _sha256(path), "size": path.stat().st_size, "binary_architecture": arch, "host_architecture": host_architecture(), "cpu_features": features, "required_isa": required_isa or "unknown", "can_launch": can_launch, "blockers": blockers, "executed": False}


def inspect_gguf(model: Path | str, available_memory_bytes: int | None = None, headroom_bytes: int = 2 * 1024**3) -> dict[str, Any]:
    path = Path(model).resolve(strict=True)
    if not path.is_file():
        raise RuntimeError("Select an existing regular local file; no downloads are performed")
    with path.open("rb") as stream:
        header = stream.read(24)
    if len(header) < 24 or header[:4] != b"GGUF":
        raise RuntimeError("Selected file has no complete GGUF header")
    version, tensor_count, metadata_count = struct.unpack_from("<IQQ", header, 4)
    if version not in (2, 3) or tensor_count == 0 or metadata_count == 0:
        raise RuntimeError("Unsupported or malformed GGUF header")
    size = path.stat().st_size
    fit: str = "unknown" if available_memory_bytes is None else ("meets file-size floor; loading overhead remains unknown" if available_memory_bytes - size >= headroom_bytes else "insufficient headroom")
    return {"path": str(path), "sha256": _sha256(path), "size_bytes": size, "gguf_version": version, "tensor_count": tensor_count, "metadata_count": metadata_count, "available_memory_bytes": available_memory_bytes, "headroom_bytes": headroom_bytes, "memory_fit": fit, "downloaded": False}


def require_windows_cpu_prerequisite(binary: Path | str) -> None:
    """Fail closed before the explicit Windows CPU validation lane opens Desk."""
    if os.name != "nt":
        return
    import ctypes
    executable = Path(binary).resolve(strict=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    previous = ctypes.c_uint()
    if not kernel.SetThreadErrorMode(0x8003, ctypes.byref(previous)):
        raise RuntimeError("Could not set Windows CPU loader diagnostics; Desk was not started")
    try:
        try:
            probe = subprocess.run([str(executable), "--version"], cwd=executable.parent,
                                   capture_output=True, timeout=12)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError("Windows CPU prerequisite probe did not complete; Desk was not started") from exc
    finally:
        kernel.SetThreadErrorMode(previous.value, None)
    status = probe.returncode & 0xFFFFFFFF
    if status == 0xC0000135:
        raise RuntimeError("Windows CPU runtime dependency missing (0xC0000135). Install or repair the "
                           "official Microsoft Visual C++ v14 x64 Redistributable and check the pinned "
                           "runtime archive. Desk was not started; no fallback.")
    if status:
        raise RuntimeError(f"Windows CPU runtime prerequisite failed (0x{status:08X}); "
                           "Desk was not started; no fallback.")


def launch_cpu_server(binary: Path | str, model: Path | str, *, required_isa: str, threads: int, context: int, port: int = 8080, model_alias: str | None = None, api_key_file: Path | None = None) -> subprocess.Popen[bytes]:
    """Run one explicitly selected llama-server as a foreground CPU-only child."""
    runtime = inspect_runtime(binary, required_isa)
    if not runtime["can_launch"]:
        raise RuntimeError("Runtime launch blocked: " + "; ".join(runtime["blockers"]))
    available = available_ram_bytes()
    model_info = inspect_gguf(model, available_memory_bytes=available)
    if model_info["memory_fit"] != "meets file-size floor; loading overhead remains unknown":
        raise RuntimeError(f"Model launch blocked by memory preflight: {model_info['memory_fit']}")
    cores = os.cpu_count()
    if cores is None or not 1 <= threads <= cores:
        raise RuntimeError("Thread count must be within the measured logical CPU count")
    if not 512 <= context <= 32768 or not 1024 <= port <= 65535:
        raise RuntimeError("Context must be 512..32768 and port must be 1024..65535")
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
    argv = [str(Path(binary).resolve()), "--model", str(Path(model).resolve()), "--host", "127.0.0.1", "--port", str(port), "--threads", str(threads), "--ctx-size", str(context), "--n-gpu-layers", "0"]
    if model_alias is not None:
        if not model_alias.isascii() or not model_alias.replace("-", "").replace(".", "").isalnum() or len(model_alias) > 100:
            raise RuntimeError("Invalid local model alias")
        argv += ["--alias", model_alias]
    if api_key_file is not None:
        argv += ["--api-key-file", str(api_key_file.resolve(strict=True))]
    return subprocess.Popen(argv, cwd=str(Path(binary).resolve().parent), env=env)


def chat(server_port: int, model_id: str, prompt: str, cancel: Callable[[], bool] | None = None, timeout: float = 180.0, *, max_tokens: int | None = None, api_key: str | None = None) -> dict[str, Any]:
    """Call only a loopback llama.cpp OpenAI-compatible streaming endpoint."""
    if not 1024 <= server_port <= 65535 or not model_id or len(model_id) > 200 or not prompt.strip() or len(prompt) > 10_000:
        raise RuntimeError("Invalid local server port, model id, or bounded prompt")
    request = {"model": model_id, "messages": [{"role": "user", "content": prompt}], "stream": True}
    if max_tokens is not None:
        if not 1 <= max_tokens <= 1024:
            raise RuntimeError("Invalid CPU token limit")
        request["max_tokens"] = max_tokens
    body = json.dumps(request, ensure_ascii=False).encode("utf-8")
    if len(body) > 64_000:
        raise RuntimeError("Request exceeds the 64 KB limit")
    conn = http.client.HTTPConnection("127.0.0.1", server_port, timeout=5)
    started = time.monotonic()
    first = None
    chunks: list[str] = []
    total = 0
    usage_tokens = None
    saw_done = False
    finish_reason: str | None = None
    try:
        headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
        if api_key is not None:
            headers["Authorization"] = f"Bearer {api_key}"
        conn.request("POST", "/v1/chat/completions", body=body, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"llama.cpp server returned HTTP {response.status}; no retry or route change was attempted")
        if "text/event-stream" not in response.getheader("Content-Type", ""):
            raise RuntimeError("llama.cpp server did not return a streaming response")
        while True:
            if cancel and cancel():
                raise RuntimeError("Local generation cancelled")
            if time.monotonic() - started > timeout:
                raise TimeoutError("llama.cpp generation exceeded its time limit")
            line = response.readline(16_384)
            if not line:
                break
            total += len(line)
            if total > 2_000_000:
                raise RuntimeError("llama.cpp response exceeded the 2 MB limit")
            if not line.startswith(b"data:"):
                continue
            raw = line[5:].strip()
            if raw == b"[DONE]":
                saw_done = True
                break
            try:
                item = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise RuntimeError("llama.cpp returned malformed streaming JSON") from exc
            if not isinstance(item, dict) or item.get("model") != model_id:
                raise RuntimeError("llama.cpp response model identity does not match the selected model")
            choices = item.get("choices")
            delta = choices[0].get("delta") if isinstance(choices, list) and choices and isinstance(choices[0], dict) else None
            text = delta.get("content") if isinstance(delta, dict) else None
            if isinstance(text, str) and text:
                if first is None:
                    first = time.monotonic() - started
                chunks.append(text)
            if isinstance(choices, list) and choices and isinstance(choices[0], dict) and isinstance(choices[0].get("finish_reason"), str):
                finish_reason = choices[0]["finish_reason"]
            usage = item.get("usage")
            if isinstance(usage, dict) and isinstance(usage.get("completion_tokens"), int):
                usage_tokens = usage["completion_tokens"]
        answer = "".join(chunks)
        if not answer.strip() or not saw_done or finish_reason is None or finish_reason == "length":
            raise RuntimeError("llama.cpp response was empty or incomplete")
        elapsed = max(0.001, time.monotonic() - started)
        tokens = usage_tokens if usage_tokens is not None else max(1, (len(answer) + 3) // 4)
        return {"answer": answer, "first_token_seconds": first, "elapsed_seconds": elapsed, "completion_tokens": usage_tokens, "estimated_tokens_per_second": tokens / elapsed, "token_rate_is_estimated": usage_tokens is None, "model": model_id, "destination": "127.0.0.1; upstream locality unverified"}
    finally:
        conn.close()


def choose_worker(workers: list[dict[str, Any]], accuracy_floor: float = 0.9) -> dict[str, Any]:
    """Choose using observed eligibility first, then success, queue and finish estimate."""
    eligible = []
    for worker in workers:
        if not worker.get("available") or not worker.get("policy_allowed", False):
            continue
        if worker.get("accuracy") is None or worker["accuracy"] < accuracy_floor:
            continue
        if worker.get("estimated_seconds") is None:
            continue
        eligible.append(worker)
    if not eligible:
        return {"worker": None, "reason": "No available, policy-approved worker met the measured accuracy floor; keep work local or pause."}
    eligible.sort(key=lambda w: (-w["accuracy"], w.get("queue_seconds", float("inf")), w["estimated_seconds"]))
    worker = eligible[0]
    return {"worker": worker["name"], "reason": f"Measured accuracy {worker['accuracy']:.2f} met the {accuracy_floor:.2f} floor; queue {worker.get('queue_seconds', 'unknown')} s; estimated finish {worker['estimated_seconds']} s."}


def route_task(task: str, workers: list[dict[str, Any]], accuracy_floor: float = 0.9) -> dict[str, Any]:
    if task in {"hash", "index", "search", "ocr_preprocess"}:
        local = next((worker for worker in workers if worker.get("name") == "this computer" and worker.get("available") and worker.get("policy_allowed")), None)
        if local:
            return {"worker": local["name"], "reason": f"{task} is deterministic local work; no model generation is needed."}
    return choose_worker(workers, accuracy_floor)


def index_offload_value(baseline_seconds: float, peer_seconds: float, transfer_seconds: float) -> dict[str, Any]:
    if min(baseline_seconds, peer_seconds, transfer_seconds) < 0:
        raise RuntimeError("Timing measurements must be non-negative")
    total = peer_seconds + transfer_seconds
    saving = baseline_seconds - total
    return {"baseline_seconds": baseline_seconds, "peer_compute_seconds": peer_seconds, "transfer_seconds": transfer_seconds, "offloaded_total_seconds": total, "seconds_saved": saving, "recommendation": "offload" if saving > 0 else "leave worker asleep; transfer and remote time add no value"}
