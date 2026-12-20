"""Closed phone transport contract. No carrier, cloud, microphone, or network code."""
from __future__ import annotations

import hmac
import http.client
import json
import re
import secrets
import time
from threading import Lock
from dataclasses import dataclass
from typing import Protocol


class BridgeError(ValueError):
    pass


CAPABILITIES = {
    "local": {"state": "review_loopback", "carrier": False, "browser_calls": False},
    "twilio": {"state": "planned", "carrier": True},
    "sip": {"state": "planned", "carrier": True},
    "telnyx": {"state": "candidate", "carrier": True},
    "vonage": {"state": "candidate", "carrier": True},
}
DISCLOSURE = "Hello. I'm FLOCK, an AI assistant. James isn't available. Please email him if you need a reply."
PRESET = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}")
NUMBER = re.compile(r"\+[1-9][0-9]{7,14}")


def status() -> dict:
    return {"default": "local", "transports": {k: dict(v) for k, v in CAPABILITIES.items()},
            "live_dialing": False, "sms": False, "recording": False, "paid_fallback": False,
            "voice_studio": "not configured or verified by this bridge"}


def voice_status() -> dict:
    """Explicit read-only probe of the verified Voice Studio loopback address."""
    result = {"voice_studio": "unreachable", "synthesis_enabled": False, "cloud_fallback": False}
    client = http.client.HTTPConnection("127.0.0.1", 3900, timeout=2)
    try:
        client.request("GET", "/health")
        response = client.getresponse()
        if response.status not in (200, 503):
            result["voice_studio"] = "unrecognized_response"
            return result
        content = response.read(8193)
        if len(content) > 8192:
            result["voice_studio"] = "unrecognized_response"
            return result
        body = json.loads(content)
        if not isinstance(body, dict) or not isinstance(body.get("version"), str):
            result["voice_studio"] = "unrecognized_response"
        elif response.status == 200 and body.get("status") == "ok" and body.get("engine") == "omnivoice":
            result["voice_studio"] = "health_ok"
        elif response.status == 503 and body.get("status") == "starting":
            result["voice_studio"] = "starting"
        else:
            result["voice_studio"] = "unrecognized_response"
    except (ValueError, UnicodeError):
        result["voice_studio"] = "unrecognized_response"
    except (OSError, http.client.HTTPException):
        pass
    finally:
        client.close()
    return result


class Transport(Protocol):
    def send(self, content: str | bytes) -> None: ...
    def clear(self) -> None: ...
    def stop(self) -> None: ...


class LocalVoice(Protocol):
    def synthesize(self, text: str, preset_id: str) -> bytes: ...


class Loopback:
    def __init__(self) -> None:
        self.frames: list[str | bytes] = []
        self.closed = False

    def send(self, content: str | bytes) -> None:
        if self.closed:
            raise BridgeError("Session already stopped")
        self.frames.append(content)

    def clear(self) -> None:
        self.frames.clear()

    def stop(self) -> None:
        self.clear()
        self.closed = True


class Bridge:
    def __init__(self, transport: Transport, voice: LocalVoice | None = None):
        self.transport, self.voice = transport, voice
        self.active = True
        self._lock = Lock()
        self._generation = 0

    def speak(self, text: str, *, preset_id: str | None = None,
              permitted_presets: frozenset[str] = frozenset()) -> None:
        with self._lock:
            if not self.active:
                raise BridgeError("Session already stopped")
            generation = self._generation
        if not isinstance(text, str) or not text.strip() or len(text) > 500:
            raise BridgeError("Text must be 1 to 500 characters")
        if preset_id is None:
            with self._lock:
                if self.active and self._generation == generation:
                    self.transport.send(text)
            return
        if not isinstance(preset_id, str) or not PRESET.fullmatch(preset_id) or preset_id not in permitted_presets:
            raise BridgeError("Preset is not explicitly approved")
        if self.voice is None:
            raise BridgeError("Local voice is unavailable; no fallback")
        audio = self.voice.synthesize(text, preset_id)
        if not isinstance(audio, bytes) or not 0 < len(audio) <= 2_000_000:
            raise BridgeError("Local voice supplied invalid or oversized audio; no fallback")
        with self._lock:
            if self.active and self._generation == generation:
                self.transport.send(audio)

    def interrupt(self) -> None:
        with self._lock:
            if self.active:
                self._generation += 1
                self.transport.clear()

    def stop(self) -> None:
        with self._lock:
            if self.active:
                self.active = False
                self._generation += 1
                self.transport.stop()


@dataclass(frozen=True)
class SelfTest:
    transport: str
    destination: str
    preset_id: str | None
    purpose: str = "owner-self-test"
    max_seconds: int = 30
    recording: bool = False
    max_cost_minor: int = 0


class SelfTestGate:
    """Future adapter boundary; approval must be bound by a trusted owner UI."""
    def __init__(self, owned_numbers: frozenset[str], approved_presets: frozenset[str] = frozenset()):
        self.owned_numbers = owned_numbers
        self.approved_presets = approved_presets
        self._approval: tuple[SelfTest, str, float] | None = None

    def approve(self, exact: SelfTest) -> str:
        if (not isinstance(exact, SelfTest)
                or exact.transport not in {"twilio", "sip", "telnyx", "vonage"}
                or not NUMBER.fullmatch(exact.destination)
                or exact.destination not in self.owned_numbers
                or exact.purpose != "owner-self-test"
                or type(exact.max_seconds) is not int or not 1 <= exact.max_seconds <= 30
                or exact.recording is not False
                or type(exact.max_cost_minor) is not int or exact.max_cost_minor != 0
                or (exact.preset_id is not None and (not PRESET.fullmatch(exact.preset_id)
                                                     or exact.preset_id not in self.approved_presets))):
            raise BridgeError("Owner-only, no-charge, no-recording self-test required")
        token = secrets.token_urlsafe(24)
        self._approval = exact, token, time.monotonic() + 120
        return token

    def consume(self, exact: SelfTest, token: str) -> None:
        approved = self._approval
        self._approval = None
        if (not approved or approved[0] != exact or time.monotonic() >= approved[2]
                or not isinstance(token, str) or not token.isascii()
                or not hmac.compare_digest(token, approved[1])):
            raise BridgeError("Exact once-only owner approval missing, expired or different")
        raise BridgeError("Live dialing disabled; no carrier adapter is registered")


def review() -> dict:
    local = Loopback()
    bridge = Bridge(local)
    bridge.speak(DISCLOSURE)
    sample = local.frames[0]
    bridge.interrupt()
    interrupted = not local.frames
    bridge.stop()
    return {"transport": "local", "state": "review_loopback", "disclosure": sample,
            "interruption_cleared": interrupted, "stopped": local.closed, "real_call": False,
            "voice_rendered": False}
