"""Cloud connection contracts and explicit, zero-spend manual handover."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
import hashlib
import re
import secrets
import time
from typing import Protocol


class Provider(StrEnum):
    LOCAL = "local"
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
