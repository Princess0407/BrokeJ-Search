"""Router-level policy: consent gate, privacy-class gating, circuit breaker,
caching. Uses a tiny fake provider instead of real HTTP for speed/determinism."""

from __future__ import annotations

import asyncio

import pytest

from cairn.core.exceptions import ConsentRequiredError, ProviderError
from cairn.llm.router import LLMRouter
from cairn.llm.schemas import EmbeddingResult, InferenceRequest, InferenceResponse


class _FakeProvider:
    def __init__(self, name: str, provider_type: str = "local") -> None:
        self.name = name
        self.provider_type = provider_type
        self.model = "fake-model"
        self.calls = 0
        self.fail_times = 0

    async def complete(self, request: InferenceRequest) -> InferenceResponse:
        self.calls += 1
        if self.fail_times > 0:
            self.fail_times -= 1
            raise ProviderError("simulated failure")
        return InferenceResponse(
            text=f"response to {request.prompt}",
            provider=self.name,
            model=self.model,
            latency_ms=1,
        )

    async def embed(self, texts: list[str]) -> EmbeddingResult:
        return EmbeddingResult(
            vectors=[[0.1, 0.2]] * len(texts),
            provider=self.name,
            model=self.model,
            dimension=2,
            latency_ms=1,
        )

    async def health_check(self) -> bool:
        return True


def _req(
    privacy_class: str = "public", prompt: str = "hi", provider: str | None = None
) -> InferenceRequest:
    return InferenceRequest(
        task_type="text_completion", privacy_class=privacy_class, prompt=prompt, provider=provider
    )


def test_remote_provider_requires_consent() -> None:
    remote = _FakeProvider("hosted", "remote")
    router = LLMRouter({"hosted": remote}, is_consented=lambda name: False)
    with pytest.raises(ConsentRequiredError):
        asyncio.run(router.complete(_req()))


def test_remote_provider_works_once_consented() -> None:
    remote = _FakeProvider("hosted", "remote")
    router = LLMRouter({"hosted": remote}, is_consented=lambda name: True)
    response, cached = asyncio.run(router.complete(_req()))
    assert response.text == "response to hi"
    assert cached is False


def test_sensitive_task_refused_for_remote_provider_even_if_consented() -> None:
    remote = _FakeProvider("hosted", "remote")
    router = LLMRouter({"hosted": remote}, is_consented=lambda name: True)
    with pytest.raises(ProviderError):
        asyncio.run(router.complete(_req(privacy_class="sensitive")))


def test_sensitive_task_allowed_for_local_provider() -> None:
    local = _FakeProvider("local", "local")
    router = LLMRouter({"local": local}, is_consented=lambda name: False)
    response, _ = asyncio.run(router.complete(_req(privacy_class="sensitive")))
    assert response.provider == "local"


def test_no_provider_configured_raises_provider_error() -> None:
    router = LLMRouter({}, is_consented=lambda name: True)
    with pytest.raises(ProviderError):
        asyncio.run(router.complete(_req()))


def test_cache_hit_on_identical_request() -> None:
    local = _FakeProvider("local", "local")
    router = LLMRouter({"local": local}, is_consented=lambda name: False)
    asyncio.run(router.complete(_req(prompt="same")))
    _, cached = asyncio.run(router.complete(_req(prompt="same")))
    assert cached is True
    assert local.calls == 1  # second call served from cache, provider not re-invoked


def test_cache_miss_on_changed_prompt() -> None:
    local = _FakeProvider("local", "local")
    router = LLMRouter({"local": local}, is_consented=lambda name: False)
    asyncio.run(router.complete(_req(prompt="one")))
    _, cached = asyncio.run(router.complete(_req(prompt="two")))
    assert cached is False
    assert local.calls == 2


def test_circuit_breaker_opens_after_repeated_failures() -> None:
    local = _FakeProvider("local", "local")
    local.fail_times = 10
    router = LLMRouter({"local": local}, is_consented=lambda name: False)
    for _ in range(3):
        with pytest.raises(ProviderError):
            asyncio.run(router.complete(_req(prompt="fail-me")))
    assert router.circuit_state("local") == "open"
    # Further calls fail fast on the open circuit without invoking the provider again.
    calls_before = local.calls
    with pytest.raises(ProviderError):
        asyncio.run(router.complete(_req(prompt="fail-me-again")))
    assert local.calls == calls_before  # breaker short-circuited, provider never called


def test_circuit_breaker_closes_on_success() -> None:
    local = _FakeProvider("local", "local")
    local.fail_times = 2
    router = LLMRouter({"local": local}, is_consented=lambda name: False)
    for _ in range(2):
        with pytest.raises(ProviderError):
            asyncio.run(router.complete(_req(prompt="recover")))
    response, _ = asyncio.run(router.complete(_req(prompt="recover")))
    assert response.provider == "local"
    assert router.circuit_state("local") == "closed"


def test_unknown_provider_name_is_rejected() -> None:
    local = _FakeProvider("local", "local")
    router = LLMRouter({"local": local}, is_consented=lambda name: False)
    with pytest.raises(ProviderError):
        asyncio.run(router.complete(_req(provider="does-not-exist")))


def test_priority_order_picks_lower_number_first_when_no_provider_named() -> None:
    a = _FakeProvider("a", "local")
    b = _FakeProvider("b", "local")
    router = LLMRouter({"a": a, "b": b}, is_consented=lambda name: False)
    router.set_priority("a", 10)
    router.set_priority("b", 1)
    response, _ = asyncio.run(router.complete(_req()))
    assert response.provider == "b"


def test_task_assignment_overrides_priority() -> None:
    a = _FakeProvider("a", "local")
    b = _FakeProvider("b", "local")
    router = LLMRouter({"a": a, "b": b}, is_consented=lambda name: False)
    router.set_priority("a", 1)
    router.set_priority("b", 10)
    router.set_task_assignment("text_completion", "b")
    response, _ = asyncio.run(router.complete(_req()))
    assert response.provider == "b"


def test_privacy_gate_cannot_be_bypassed_by_task_assignment_or_priority() -> None:
    remote = _FakeProvider("hosted", "remote")
    local = _FakeProvider("local", "local")
    router = LLMRouter({"hosted": remote, "local": local}, is_consented=lambda name: True)
    router.set_task_assignment("text_completion", "hosted")
    router.set_priority("hosted", 1)
    router.set_priority("local", 100)
    # Sensitive data must still fall through to the local provider, never to
    # the remote one, no matter how it's assigned or prioritized.
    response, _ = asyncio.run(router.complete(_req(privacy_class="sensitive")))
    assert response.provider == "local"


def test_fallback_skips_unconsented_remote_and_uses_next_eligible() -> None:
    remote = _FakeProvider("hosted", "remote")
    local = _FakeProvider("local", "local")
    router = LLMRouter({"hosted": remote, "local": local}, is_consented=lambda name: False)
    router.set_priority("hosted", 1)
    router.set_priority("local", 2)
    response, _ = asyncio.run(router.complete(_req()))
    assert response.provider == "local"


def test_no_eligible_provider_raises_with_reasons() -> None:
    remote = _FakeProvider("hosted", "remote")
    router = LLMRouter({"hosted": remote}, is_consented=lambda name: False)
    with pytest.raises(ProviderError):
        asyncio.run(router.complete(_req(privacy_class="sensitive")))


def test_explicit_provider_name_is_never_swapped_even_if_ineligible() -> None:
    remote = _FakeProvider("hosted", "remote")
    local = _FakeProvider("local", "local")
    router = LLMRouter({"hosted": remote, "local": local}, is_consented=lambda name: False)
    # Naming "hosted" explicitly for a sensitive task must fail outright,
    # never silently fall back to "local".
    with pytest.raises(ProviderError):
        asyncio.run(router.complete(_req(privacy_class="sensitive", provider="hosted")))


def test_forget_provider_clears_priority_and_assignment() -> None:
    a = _FakeProvider("a", "local")
    b = _FakeProvider("b", "local")
    router = LLMRouter({"a": a, "b": b}, is_consented=lambda name: False)
    router.set_priority("a", 1)
    router.set_task_assignment("text_completion", "a")
    router.forget_provider("a")
    assert "a" not in router.priorities
    assert "text_completion" not in router.task_assignments
