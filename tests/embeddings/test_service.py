"""EmbeddingService: optional, rebuildable, cache-key invalidation on content
change. Uses a fake provider wired into the real router (no network)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from cairn.core.exceptions import ProviderError
from cairn.database.models import EmbeddingIndexEntry
from cairn.llm.router import LLMRouter
from cairn.llm.schemas import EmbeddingResult, InferenceRequest, InferenceResponse
from cairn.runtime import Runtime


class _CountingEmbeddingProvider:
    name = "fake"
    provider_type = "local"
    model = "fake-embed-model"

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, request: InferenceRequest) -> InferenceResponse:  # pragma: no cover
        raise NotImplementedError

    async def embed(self, texts: list[str]) -> EmbeddingResult:
        self.calls += 1
        # Deterministic vector derived from text length so changed content
        # produces a different vector, proving cache invalidation is real.
        return EmbeddingResult(
            vectors=[[float(len(t)), 1.0] for t in texts],
            provider=self.name,
            model=self.model,
            dimension=2,
            latency_ms=1,
        )

    async def health_check(self) -> bool:
        return True


def _wire_fake_provider(runtime: Runtime) -> _CountingEmbeddingProvider:
    fake = _CountingEmbeddingProvider()
    runtime.llm.providers = {"fake": fake}
    runtime.llm.router = LLMRouter({"fake": fake}, is_consented=lambda name: False)
    return fake


def test_embeddings_unavailable_without_a_configured_provider(runtime: Runtime) -> None:
    assert runtime.embeddings.is_available() is False
    with pytest.raises(ProviderError):
        runtime.embeddings.upsert("job", "job-1", "some text")


def test_upsert_writes_a_vector_row(runtime: Runtime) -> None:
    _wire_fake_provider(runtime)
    runtime.embeddings.upsert("job", "job-1", "hello world")
    with runtime.factory() as session:
        rows = list(session.scalars(select(EmbeddingIndexEntry)))
    assert len(rows) == 1
    assert rows[0].subject_id == "job-1"


def test_upsert_skips_recompute_when_content_unchanged(runtime: Runtime) -> None:
    fake = _wire_fake_provider(runtime)
    runtime.embeddings.upsert("job", "job-1", "same text")
    runtime.embeddings.upsert("job", "job-1", "same text")
    assert fake.calls == 1  # second call matched content_hash, no re-embedding


def test_upsert_recomputes_when_content_changes(runtime: Runtime) -> None:
    fake = _wire_fake_provider(runtime)
    runtime.embeddings.upsert("job", "job-1", "version one")
    runtime.embeddings.upsert("job", "job-1", "version two is longer")
    assert fake.calls == 2
    with runtime.factory() as session:
        rows = list(session.scalars(select(EmbeddingIndexEntry)))
    assert len(rows) == 1  # same subject, row updated in place, not duplicated


def test_nearest_ranks_by_similarity(runtime: Runtime) -> None:
    _wire_fake_provider(runtime)
    runtime.embeddings.upsert("job", "short", "ab")
    runtime.embeddings.upsert("job", "long", "abcdefghij")
    results = runtime.embeddings.nearest("job", "abcdefghij", top_k=2)
    ranked_ids = [subject_id for subject_id, _score in results]
    assert ranked_ids[0] == "long"  # closest match to the query text's own length
