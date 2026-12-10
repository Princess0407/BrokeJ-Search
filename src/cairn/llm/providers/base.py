from __future__ import annotations

from abc import ABC, abstractmethod

from cairn.llm.schemas import EmbeddingResult, InferenceRequest, InferenceResponse, ProviderType


class InferenceProvider(ABC):
    name: str
    provider_type: ProviderType

    @abstractmethod
    async def complete(self, request: InferenceRequest) -> InferenceResponse: ...

    @abstractmethod
    async def embed(self, texts: list[str]) -> EmbeddingResult: ...

    @abstractmethod
    async def health_check(self) -> bool:
        """Cheap liveness probe. Raises on failure; returns True on success."""
        ...
