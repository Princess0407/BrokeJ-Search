from __future__ import annotations

import asyncio
import hashlib
import json
import math

from sqlalchemy import select

from cairn.core.config import Settings
from cairn.core.exceptions import ProviderError
from cairn.database import SessionFactory
from cairn.database.models import EmbeddingIndexEntry, new_id
from cairn.llm.service import LLMService


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class EmbeddingService:
    """Optional vector retrieval aid — never the source of qualification
    decisions (those stay deterministic in `evaluation`). Fully rebuildable:
    every row is keyed by content_hash, so a changed subject's old vector is
    simply superseded, never silently reused, and the whole cache can be
    dropped and rebuilt from the embedded subjects' live content at any time.
    """

    def __init__(self, factory: SessionFactory, settings: Settings, llm: LLMService) -> None:
        self.factory = factory
        self.settings = settings
        self.llm = llm

    def is_available(self) -> bool:
        return bool(self.llm.providers)

    def upsert(
        self, subject_type: str, subject_id: str, text: str, provider: str | None = None
    ) -> None:
        if not self.is_available():
            raise ProviderError("No LLM provider configured; embeddings are unavailable")
        content_hash = _content_hash(text)
        with self.factory() as session:
            existing = session.scalar(
                select(EmbeddingIndexEntry).where(
                    EmbeddingIndexEntry.subject_type == subject_type,
                    EmbeddingIndexEntry.subject_id == subject_id,
                )
            )
            if existing and existing.content_hash == content_hash:
                return  # unchanged content — cache key still valid, nothing to recompute

        result = asyncio.run(self.llm.router.embed(provider, [text]))
        vector = result.vectors[0]
        with self.factory.begin() as session:
            existing = session.scalar(
                select(EmbeddingIndexEntry).where(
                    EmbeddingIndexEntry.subject_type == subject_type,
                    EmbeddingIndexEntry.subject_id == subject_id,
                )
            )
            if existing:
                existing.content_hash = content_hash
                existing.provider = result.provider
                existing.model = result.model
                existing.dimension = result.dimension
                existing.vector_json = json.dumps(vector)
            else:
                session.add(
                    EmbeddingIndexEntry(
                        id=new_id(),
                        subject_type=subject_type,
                        subject_id=subject_id,
                        content_hash=content_hash,
                        provider=result.provider,
                        model=result.model,
                        dimension=result.dimension,
                        vector_json=json.dumps(vector),
                    )
                )

    def nearest(
        self, subject_type: str, query_text: str, top_k: int = 5, provider: str | None = None
    ) -> list[tuple[str, float]]:
        """Brute-force cosine similarity search. Local-scale only (hundreds to
        low thousands of rows) — this is a retrieval aid, not a production
        vector database, and is documented as such."""
        if not self.is_available():
            raise ProviderError("No LLM provider configured; embeddings are unavailable")

        result = asyncio.run(self.llm.router.embed(provider, [query_text]))
        query_vector = result.vectors[0]
        with self.factory() as session:
            rows = list(
                session.scalars(
                    select(EmbeddingIndexEntry).where(
                        EmbeddingIndexEntry.subject_type == subject_type
                    )
                )
            )
            scored = [
                (row.subject_id, _cosine(query_vector, json.loads(row.vector_json))) for row in rows
            ]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:top_k]

    def rebuild(
        self, subject_type: str, subjects: dict[str, str], provider: str | None = None
    ) -> int:
        """Rebuild the index for a set of (subject_id -> text) pairs from
        scratch. Returns the number of entries written or refreshed."""
        count = 0
        for subject_id, text in subjects.items():
            self.upsert(subject_type, subject_id, text, provider=provider)
            count += 1
        return count
