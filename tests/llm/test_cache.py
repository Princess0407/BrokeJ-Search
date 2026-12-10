from __future__ import annotations

import pytest

from cairn.llm.cache import TTLCache, cache_key


def test_cache_key_changes_with_any_input() -> None:
    base = cache_key("p", "m", "text_completion", "prompt", "params")
    assert base != cache_key("p2", "m", "text_completion", "prompt", "params")
    assert base != cache_key("p", "m2", "text_completion", "prompt", "params")
    assert base != cache_key("p", "m", "text_completion", "prompt2", "params")
    assert base != cache_key("p", "m", "text_completion", "prompt", "params2")


def test_cache_key_stable_for_identical_input() -> None:
    assert cache_key("p", "m", "t", "x", "y") == cache_key("p", "m", "t", "x", "y")


def test_ttl_cache_expires(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [0.0]
    monkeypatch.setattr("cairn.llm.cache.time.monotonic", lambda: clock[0])
    cache: TTLCache[str] = TTLCache(ttl_seconds=5)
    cache.set("k", "v")
    assert cache.get("k") == "v"
    clock[0] = 10.0
    assert cache.get("k") is None
