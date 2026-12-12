from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

PrivacyClass = Literal["public", "personal", "sensitive"]
TaskType = Literal["text_completion", "embedding"]
ProviderType = Literal["local", "remote"]


class InferenceRequest(BaseModel):
    task_type: TaskType
    privacy_class: PrivacyClass
    prompt: str
    max_tokens: int = 512
    temperature: float = 0.2
    # Which provider to use. The router does not silently pick a different one.
    provider: str | None = None


class InferenceResponse(BaseModel):
    text: str
    provider: str
    model: str
    usage_prompt_tokens: int | None = None
    usage_completion_tokens: int | None = None
    latency_ms: int
    cached: bool = False


class EmbeddingResult(BaseModel):
    vectors: list[list[float]]
    provider: str
    model: str
    dimension: int
    latency_ms: int


class ProviderHealth(BaseModel):
    provider: str
    provider_type: ProviderType
    configured: bool
    consented: bool
    available: bool
    latency_ms: int | None = None
    error: str | None = None
    circuit_state: Literal["closed", "open", "half_open"] = "closed"


class ConsentRecord(BaseModel):
    provider: str
    disclosure_acknowledged_at: str
    consented_at: str
    revoked_at: str | None = None

    @property
    def active(self) -> bool:
        return self.revoked_at is None
