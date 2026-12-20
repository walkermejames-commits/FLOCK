"""Single typed boundary for FLOCK local model admission.

Production jobs default to the Tower admission bridge. Direct Ollama and
arbitrary URL backends are intentionally not implemented here. Alternate
adapters must be explicitly injected by a caller (tests only in this release)
and their adapter key is persisted so a restart cannot silently switch routes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol

from .runner import ModelError, ModelInfo


class LocalModelAdmission(Protocol):
    adapter_key: str
    provider_label: str

    def list_models(self) -> list[ModelInfo]: ...

    def generate(self, goal: str, model: str, cancel: Callable[[], bool] | None = None, *, idempotency_key: str | None = None) -> str: ...


@dataclass(frozen=True)
class TowerAdmissionAdapter:
    """Production FLOCK route; all model work is delegated to Tower."""

    list_models_fn: Callable[[], list[ModelInfo]]
    generate_fn: Callable[..., str]
    adapter_key: str = "tower_admitted"
    provider_label: str = "Tower-admitted local Ollama · locality unverified"

    def list_models(self) -> list[ModelInfo]:
        return self.list_models_fn()

    def generate(self, goal: str, model: str, cancel: Callable[[], bool] | None = None, *, idempotency_key: str | None = None) -> str:
        return self.generate_fn(goal, model, cancel, idempotency_key=idempotency_key)


def provider_label_for_key(key: str) -> str:
    if key == "tower_admitted":
        return "Tower-admitted local Ollama · locality unverified"
    if key == "desk_cpu_validation":
        return "Local CPU (llama.cpp validation build)"
    if key == "test_fixture_http":
        return "SIMULATED local HTTP fixture · no GPU or external provider"
    if key == "simulated":
        return "SIMULATED deterministic fixture · no model call"
    return "Unsupported adapter · blocked"


ALLOWED_ADAPTER_KEYS = frozenset({"tower_admitted", "test_fixture_http", "simulated", "desk_cpu_validation"})


def validate_adapter(adapter: LocalModelAdmission) -> None:
    if adapter.adapter_key not in ALLOWED_ADAPTER_KEYS:
        raise ModelError("Unsupported local model adapter; FLOCK only admits explicitly allowed routes")
    if not isinstance(adapter.provider_label, str) or not adapter.provider_label.strip():
        raise ModelError("Local model adapter is missing its provider label")
