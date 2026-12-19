"""Cloud connection contracts and explicit, zero-spend manual handover."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
import hashlib
import http.client
import json
import re
import secrets
import threading
import time
from typing import Protocol
from urllib.parse import urlsplit


class Provider(StrEnum):
    LOCAL = "local"
    OPENAI_API = "openai_api"
    CHATGPT = "chatgpt"
    GROK = "grok"
    GEMINI = "gemini"


class ConnectionState(StrEnum):
    DISCONNECTED = "disconnected"
    SIGNED_IN = "signed_in"
    PERMISSION_NEEDED = "permission_needed"
    PRICE_UNKNOWN = "price_unknown"
    AVAILABLE_UNDER_PLAN = "available_under_plan"
    FREE_TIER_VERIFIED = "free_tier_verified"
    QUOTA_PAUSED = "quota_paused"
    MANUAL_ONLY = "manual_only"
    REVOKED = "revoked"


@dataclass(frozen=True)
class ProviderCard:
    provider: Provider
    state: ConnectionState
    account_alias: str | None
    destination: str
    route: str
    next_action: str
    automated_inference: bool
    spend_eligible: bool = False


@dataclass(frozen=True)
class HandoverPacket:
    objective: str
    constraints: tuple[str, ...]
    source_hashes: tuple[str, ...]
    excerpts: tuple[str, ...]
    verified_progress: tuple[str, ...]
    failed_attempts: tuple[str, ...]
    pending_decision: str
    response_schema: str
    private: bool = False

    def render(self) -> str:
        sections = (
            ("Objective", self.objective),
            ("Constraints", "\n".join(f"- {x}" for x in self.constraints)),
            ("Source hashes", "\n".join(self.source_hashes)),
            ("Approved excerpts", "\n\n".join(self.excerpts)),
            ("Verified progress", "\n".join(f"- {x}" for x in self.verified_progress)),
            ("Failed attempts", "\n".join(f"- {x}" for x in self.failed_attempts)),
            ("Pending decision", self.pending_decision),
            ("Expected response schema", self.response_schema),
        )
        return "\n\n".join(f"## {name}\n{value}" for name, value in sections)

    def validate(self) -> None:
        if self.private:
            raise PermissionError("Cloud handover is unavailable inside Private Studio")
        values = (self.objective, *self.constraints, *self.source_hashes, *self.excerpts,
                  *self.verified_progress, *self.failed_attempts, self.pending_decision,
                  self.response_schema)
        if any(not isinstance(value, str) or len(value) > 20_000 for value in values):
            raise ValueError("Handover packet fields must be bounded text")
        if not self.objective.strip() or not self.response_schema.strip():
            raise ValueError("Objective and response schema are required")
        if self.source_hashes and any(not re.fullmatch(r"[0-9a-f]{64}", item) for item in self.source_hashes):
            raise ValueError("Source hashes must be SHA-256 hex digests")
        combined = "\n".join(values)
        if re.search(r"(?i)(?:sk-[A-Za-z0-9_-]{16,}|xai-[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z_-]{24,}|-----BEGIN (?:RSA |OPENSSH )?PRIVATE KEY-----)", combined):
            raise ValueError("Handover contains a credential-like value")

    @property
    def digest(self) -> str:
        self.validate()
        return hashlib.sha256(self.render().encode("utf-8")).hexdigest()


@dataclass
class Consent:
    digest: str
    destination: Provider
    expires_at: float
    used: bool = False


class ExternalAdapter(Protocol):
    provider: Provider

    def authorise(self) -> ConnectionState: ...
    def capabilities(self) -> dict[str, object]: ...
    def cost_eligibility(self, model: str) -> tuple[bool, str]: ...
    def prepare(self, packet: HandoverPacket) -> str: ...
    def execute(self, model: str, packet: HandoverPacket) -> str: ...
    def cancel(self, task_id: str) -> None: ...
    def disconnect(self) -> None: ...


class ManualAdapter:
    """Manual-only adapter. No accounts, clipboard, browser or provider calls."""
    def __init__(self, provider: Provider, homepage: str):
        if provider is Provider.LOCAL:
            raise ValueError("Local inference uses the local model adapter")
        self.provider = provider
        self.homepage = homepage

    def authorise(self) -> ConnectionState:
        return ConnectionState.MANUAL_ONLY

    def capabilities(self) -> dict[str, object]:
        return {"manual_handover": True, "automated_inference": False, "models": [], "spend_eligible": False}

    def cost_eligibility(self, model: str) -> tuple[bool, str]:
        return False, "No provider/model has a verified hard zero-spend limit"

    def prepare(self, packet: HandoverPacket) -> str:
        packet.validate()
        return packet.render()

    def execute(self, model: str, packet: HandoverPacket) -> str:
        raise PermissionError("Automated external inference is disabled by the zero-spend policy")

    def cancel(self, task_id: str) -> None:
        return None

    def disconnect(self) -> None:
        return None


class ConnectionDesk:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.adapters = {
            Provider.CHATGPT: ManualAdapter(Provider.CHATGPT, "https://chatgpt.com/"),
            Provider.GROK: ManualAdapter(Provider.GROK, "https://grok.com/"),
            Provider.GEMINI: ManualAdapter(Provider.GEMINI, "https://gemini.google.com/"),
        }
        self._consents: dict[str, Consent] = {}
        self.provider_calls = 0

    def cards(self) -> tuple[ProviderCard, ...]:
        return (
            ProviderCard(Provider.LOCAL, ConnectionState.PERMISSION_NEEDED, None, "This computer; Ollama runtime locality is unverified", "Installed local models", "Verify local runtime and select an installed model", True),
            ProviderCard(Provider.OPENAI_API, ConnectionState.MANUAL_ONLY, None, "OpenAI API at api.openai.com", "Responses API; metered API billing", "Choose a configured model and preview a request; sending is locked until hard zero-spend is verified", False),
            ProviderCard(Provider.CHATGPT, ConnectionState.MANUAL_ONLY, None, "ChatGPT account chosen by you", "Open ChatGPT and copy task", "Preview and select text to copy", False),
            ProviderCard(Provider.GROK, ConnectionState.MANUAL_ONLY, None, "Grok account chosen by you", "Open Grok and copy task; developer API is metered", "Preview and select text to copy", False),
            ProviderCard(Provider.GEMINI, ConnectionState.MANUAL_ONLY, None, "Gemini account chosen by you", "Open Gemini and copy task; API billing eligibility unknown", "Preview and select text to copy", False),
        )

    def consent(self, packet: HandoverPacket, destination: Provider, *, ttl_seconds: int = 300) -> Consent:
        if destination not in self.adapters or not 1 <= ttl_seconds <= 900:
            raise ValueError("Manual destination or approval lifetime is invalid")
        digest = packet.digest
        token = secrets.token_urlsafe(32)
        grant = Consent(digest, destination, self.clock() + ttl_seconds)
        self._consents[token] = grant
        return Consent(token, destination, grant.expires_at)

    def prepare_manual(self, packet: HandoverPacket, approval: Consent) -> tuple[str, str]:
        packet.validate()
        stored = self._consents.get(approval.digest)
        if stored is None or stored.used or stored.expires_at <= self.clock():
            raise PermissionError("Handover consent is expired, cancelled or already used")
        if stored.destination != approval.destination or stored.digest != packet.digest:
            raise PermissionError("Handover payload changed after approval")
        stored.used = True
        return self.adapters[stored.destination].prepare(packet), self.adapters[stored.destination].homepage

    def cancel_consent(self, approval: Consent) -> None:
        self._consents.pop(approval.digest, None)

    def import_reply(self, text: str, approval: Consent) -> dict[str, object]:
        if approval.destination not in self.adapters or not text.strip() or len(text) > 100_000:
            raise ValueError("Imported response must be bounded non-empty text from a manual provider")
        return {"text": text, "origin": f"manual_unverified:{approval.destination.value}", "trusted": False, "requires_review": True}


@dataclass(frozen=True)
class PreparedModelRoute:
    provider: str
    host: str
    model: str
    payload: dict[str, object]
    digest: str


@dataclass(frozen=True)
class NamedModelRoute:
    """A provider/model on one explicit host; this build admits only the MSI host."""

    host_id: str
    host: str
    provider: str
    model: str
    locality: str

    @classmethod
    def local_msi(cls, model: str) -> "NamedModelRoute":
        if not isinstance(model, str) or not model.strip() or len(model) > 200:
            raise ValueError("Choose an exact installed model name")
        return cls("msi", "This computer (MSI)", "Tower-admitted local Ollama", model.strip(), "unverified")


@dataclass
class RouteApproval:
    digest: str
    provider: str
    model: str
    expires_at: float
    used: bool = False


class OpenAIResponsesAdapter:
    """Responses API request contract; live dispatch is locked by zero-spend policy."""

    provider = "openai_api"
    host = "api.openai.com"
    endpoint = "https://api.openai.com/v1/responses"
    max_input_chars = 20_000
    max_output_tokens = 1024

    def __init__(self, clock=time.time):
        self.clock = clock
        self._approvals: dict[str, RouteApproval] = {}
        self._approval_lock = threading.Lock()
        self.fixture_requests = 0

    def prepare(self, model: str, objective: str, approved_context: tuple[str, ...] = (), *, private: bool = False) -> PreparedModelRoute:
        if private:
            raise PermissionError("Cloud routes are unavailable for private work")
        if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,99}", model):
            raise ValueError("Choose an exact configured OpenAI API model name")
        values = (objective, *approved_context)
        if any(not isinstance(value, str) for value in values):
            raise ValueError("Objective and approved context must be bounded text")
        if any(len(value) > self.max_input_chars for value in values):
            raise ValueError("Objective and approved context exceed the 20,000 character limit")
        if not objective.strip() or sum(len(value) for value in values) > self.max_input_chars:
            raise ValueError("Objective and approved context are empty or exceed the 20,000 character limit")
        content = [{"type": "input_text", "text": objective}]
        content.extend({"type": "input_text", "text": excerpt} for excerpt in approved_context)
        payload: dict[str, object] = {
            "model": model,
            "input": [{"role": "user", "content": content}],
            "max_output_tokens": self.max_output_tokens,
            "store": False,
        }
        digest = self._digest(self.provider, self.host, model, payload)
        return PreparedModelRoute(self.provider, self.host, model, payload, digest)

    @staticmethod
    def _digest(provider: str, host: str, model: str, payload: dict[str, object]) -> str:
        canonical = json.dumps({"provider": provider, "host": host, "model": model, "payload": payload}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    def approve(self, prepared: PreparedModelRoute, digest: str, *, ttl_seconds: int = 300) -> tuple[str, float]:
        if not 1 <= ttl_seconds <= 900 or not secrets.compare_digest(self._digest(prepared.provider, prepared.host, prepared.model, prepared.payload), prepared.digest) or not secrets.compare_digest(prepared.digest, digest):
            raise PermissionError("Preview changed; prepare the exact provider, model and payload again")
        token = secrets.token_urlsafe(32)
        expires = self.clock() + ttl_seconds
        with self._approval_lock:
            self._approvals[token] = RouteApproval(prepared.digest, prepared.provider, prepared.model, expires)
        return token, expires

    def _consume_approval(self, prepared: PreparedModelRoute, token: str) -> None:
        current_digest = self._digest(prepared.provider, prepared.host, prepared.model, prepared.payload)
        if not secrets.compare_digest(current_digest, prepared.digest):
            raise PermissionError("Approved payload changed after preview; preview again")
        with self._approval_lock:
            approval = self._approvals.get(token)
            if approval is None or approval.used or approval.expires_at <= self.clock():
                raise PermissionError("Route approval is missing, expired, cancelled or already used")
            if (approval.digest, approval.provider, approval.model) != (prepared.digest, prepared.provider, prepared.model):
                raise PermissionError("Approved provider, model or payload changed; preview again")
            approval.used = True

    def dispatch(self, prepared: PreparedModelRoute, approval_token: str) -> str:
        """Live generation stays unavailable until a hard zero-spend route exists."""
        self._consume_approval(prepared, approval_token)
        raise PermissionError("OpenAI API dispatch is locked: no verified hard zero-spend arrangement is configured; ChatGPT subscriptions are separate from API billing")

    def cancel(self, approval_token: str) -> None:
        with self._approval_lock:
            self._approvals.pop(approval_token, None)

    def send_loopback_fixture(self, prepared: PreparedModelRoute, approval_token: str, fixture_url: str) -> str:
        """Exercise the wire contract against an explicitly supplied loopback test server only."""
        url = urlsplit(fixture_url)
        if url.scheme != "http" or url.hostname != "127.0.0.1" or url.username is not None or url.password is not None or not url.port or url.path != "/v1/responses" or url.query or url.fragment:
            raise PermissionError("Fixture transport must target a loopback /v1/responses endpoint")
        self._consume_approval(prepared, approval_token)
        connection = http.client.HTTPConnection(url.hostname, url.port, timeout=5)
        try:
            body = json.dumps(prepared.payload, ensure_ascii=False).encode("utf-8")
            self.fixture_requests += 1
            connection.request("POST", url.path, body=body, headers={"Authorization": "Bearer fixture-only", "Content-Type": "application/json"})
            response = connection.getresponse()
            raw = response.read(1_000_001)
            if response.status != 200:
                raise ValueError(f"Loopback OpenAI fixture returned HTTP {response.status}; no retry was attempted")
            if len(raw) > 1_000_000:
                raise ValueError("Loopback OpenAI fixture response exceeded 1 MB")
            try:
                result = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise ValueError("Loopback OpenAI fixture returned malformed JSON") from exc
            if not isinstance(result, dict) or result.get("model") != prepared.model or not isinstance(result.get("output"), list):
                raise ValueError("Loopback OpenAI fixture response did not match the selected model or Responses API shape")
            texts = []
            for item in result["output"]:
                if not isinstance(item, dict) or item.get("type") != "message" or not isinstance(item.get("content"), list):
                    continue
                for part in item["content"]:
                    if isinstance(part, dict) and part.get("type") == "output_text" and isinstance(part.get("text"), str):
                        texts.append(part["text"])
            answer = "".join(texts)
            if not answer.strip():
                raise ValueError("Loopback OpenAI fixture response contained no output text")
            return answer
        finally:
            connection.close()
