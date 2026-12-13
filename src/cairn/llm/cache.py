from __future__ import annotations

import hashlib
import time


def cache_key(provider: str, model: str, task_type: str, prompt: str, params: str) -> str:
    """Cache key over every input that materially affects the output. Changing
    any of these (including the model or the provider) invalidates the cache —
    there is no key collision across providers/models by construction."""
    digest = hashlib.sha256()
    for part in (provider, model, task_type, prompt, params):
        digest.update(part.encode())
        digest.update(b"\x00")
    return digest.hexdigest()


class TTLCache[T]:
    """Small in-memory TTL cache. Not persisted — a process restart is a
    correct, safe invalidation (embeddings/completions are rebuildable)."""

    def __init__(self, ttl_seconds: float = 300.0) -> None:
        self.ttl_seconds = ttl_seconds
        self._store: dict[str, tuple[float, T]] = {}

    def get(self, key: str) -> T | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if time.monotonic() >= expires_at:
            del self._store[key]
            return None
        return value

    def set(self, key: str, value: T) -> None:
        self._store[key] = (time.monotonic() + self.ttl_seconds, value)

    def clear(self) -> None:
        self._store.clear()
