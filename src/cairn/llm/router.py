from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Callable

from cairn.core.exceptions import ConsentRequiredError, ProviderError, ProviderOutputError
from cairn.llm.cache import TTLCache, cache_key
from cairn.llm.circuit_breaker import CircuitBreaker, State
from cairn.llm.providers.base import InferenceProvider
from cairn.llm.schemas import EmbeddingResult, InferenceRequest, InferenceResponse

_PRIVACY_RANK = {"public": 0, "personal": 1, "sensitive": 2}

# Hardcoded safety rule, not configurable: a remote provider may never receive
# a task classified above "personal". Sensitive data never leaves the
# workstation regardless of consent. See docs/provider_policy.md.
_REMOTE_MAX_PRIVACY_CLASS = "personal"
_REQUEST_TIMEOUT_SECONDS = 30.0


class LLMRouter:
    """Privacy-gated dispatch across configured providers.

    An explicitly named provider (`request.provider`) is never swapped out —
    it either runs or raises a precise error. Only when no provider is named
    does the router choose one itself, and then only among providers that
    *independently* satisfy privacy, consent and availability for this task;
    priority (`self.priorities`) and the task's assignment
    (`self.task_assignments`) just order that already-eligible set. Privacy
    and consent are never relaxed to make a "higher priority" or "assigned"
    provider usable — see `_eligible_candidates`."""

    def __init__(
        self,
        providers: dict[str, InferenceProvider],
        is_consented: Callable[[str], bool],
        cache_ttl_seconds: float = 300.0,
        request_timeout_seconds: float = _REQUEST_TIMEOUT_SECONDS,
        priorities: dict[str, int] | None = None,
        task_assignments: dict[str, str] | None = None,
    ) -> None:
        self.providers = providers
        self._is_consented = is_consented
        self._cache: TTLCache[InferenceResponse] = TTLCache(ttl_seconds=cache_ttl_seconds)
        self._breakers: dict[str, CircuitBreaker] = {name: CircuitBreaker() for name in providers}
        self.request_timeout_seconds = request_timeout_seconds
        self.priorities: dict[str, int] = dict(priorities or {})
        self.task_assignments: dict[str, str] = dict(task_assignments or {})

    def set_priority(self, name: str, priority: int) -> None:
        self.priorities[name] = priority

    def set_task_assignment(self, task_type: str, provider_name: str | None) -> None:
        if provider_name is None:
            self.task_assignments.pop(task_type, None)
        else:
            self.task_assignments[task_type] = provider_name

    def forget_provider(self, name: str) -> None:
        self.priorities.pop(name, None)
        self.task_assignments = {k: v for k, v in self.task_assignments.items() if v != name}

    def _is_available(self, name: str) -> bool:
        breaker = self._breakers.get(name)
        return breaker is None or breaker.state != "open"

    def _check_privacy_policy(self, provider: InferenceProvider, privacy_class: str) -> None:
        if provider.provider_type == "remote":
            if _PRIVACY_RANK[privacy_class] > _PRIVACY_RANK[_REMOTE_MAX_PRIVACY_CLASS]:
                raise ProviderError(
                    f"Task privacy class {privacy_class!r} may not be sent to remote "
                    f"provider {provider.name!r}; use a local provider for this task"
                )

    def _check_consent(self, provider: InferenceProvider) -> None:
        if provider.provider_type == "remote" and not self._is_consented(provider.name):
            raise ConsentRequiredError(
                f"No active consent for provider {provider.name!r}. "
                "Grant consent explicitly before dispatching to a remote provider."
            )

    def _check_eligible(self, provider: InferenceProvider, privacy_class: str) -> None:
        self._check_privacy_policy(provider, privacy_class)
        self._check_consent(provider)
        if not self._is_available(provider.name):
            raise ProviderError(f"Provider {provider.name!r} is currently unavailable")

    def _ordered_names(self, task_type: str) -> list[str]:
        assigned = self.task_assignments.get(task_type)
        rest = sorted(self.providers, key=lambda n: self.priorities.get(n, 100))
        ordered = [assigned] if assigned in self.providers else []
        ordered += [n for n in rest if n != assigned]
        return ordered

    def _resolve_provider(
        self, name: str | None, task_type: str, privacy_class: str
    ) -> InferenceProvider:
        if name is not None:
            provider = self.providers.get(name)
            if provider is None:
                raise ProviderError(f"Provider {name!r} is not configured")
            return provider
        if not self.providers:
            raise ProviderError("No LLM provider is configured; running in No-LLM mode")
        candidates = self._ordered_names(task_type)
        failures: list[tuple[str, Exception]] = []
        for candidate_name in candidates:
            provider = self.providers[candidate_name]
            try:
                self._check_eligible(provider, privacy_class)
            except (ProviderError, ConsentRequiredError) as exc:
                failures.append((candidate_name, exc))
                continue
            return provider
        # Exactly one candidate was ever in play (the common case: a single
        # configured provider) -- surface its own exception type/message
        # unchanged, so callers depending on e.g. ConsentRequiredError still
        # get it. Only when there was a real choice among >=2 candidates and
        # *all* were ineligible do we summarize into one combined error.
        if len(failures) == 1:
            raise failures[0][1]
        raise ProviderError(
            "No provider is eligible for this task (task_type="
            f"{task_type!r}, privacy_class={privacy_class!r}): "
            + "; ".join(f"{name}: {exc}" for name, exc in failures)
        )

    async def complete(self, request: InferenceRequest) -> tuple[InferenceResponse, bool]:
        """Returns (response, was_cache_hit)."""
        provider = self._resolve_provider(
            request.provider, request.task_type, request.privacy_class
        )
        # An explicitly named provider still gets the precise, non-skipped
        # checks below; a self-chosen one already passed them in
        # `_resolve_provider`'s eligibility filter.
        self._check_privacy_policy(provider, request.privacy_class)
        self._check_consent(provider)

        key = cache_key(
            provider.name,
            getattr(provider, "model", ""),
            request.task_type,
            request.prompt,
            f"{request.max_tokens}:{request.temperature}",
        )
        cached = self._cache.get(key)
        if cached is not None:
            return cached.model_copy(update={"cached": True}), True

        breaker = self._breakers[next(k for k, v in self.providers.items() if v is provider)]
        breaker.before_call()
        try:
            response = await asyncio.wait_for(
                provider.complete(request), timeout=self.request_timeout_seconds
            )
        except TimeoutError as exc:
            breaker.record_failure()
            raise ProviderError(f"{provider.name} exceeded {self.request_timeout_seconds}s") from (
                exc
            )
        except ProviderError:
            breaker.record_failure()
            raise
        breaker.record_success()
        self._cache.set(key, response)
        return response, False

    async def embed(self, provider_name: str | None, texts: list[str]) -> EmbeddingResult:
        # Embeddings carry no privacy_class today (see InferenceRequest), so
        # when the caller doesn't name a provider, treat the data as the most
        # sensitive class for fallback purposes: only a local provider can be
        # auto-selected. An explicitly named remote provider is unaffected
        # (checked by `_check_consent` below, as before).
        provider = self._resolve_provider(provider_name, "embedding", "sensitive")
        self._check_consent(provider)
        breaker_key = next(k for k, v in self.providers.items() if v is provider)
        breaker = self._breakers[breaker_key]
        breaker.before_call()
        try:
            result = await asyncio.wait_for(
                provider.embed(texts), timeout=self.request_timeout_seconds
            )
        except TimeoutError as exc:
            breaker.record_failure()
            raise ProviderError(f"{provider.name} exceeded {self.request_timeout_seconds}s") from (
                exc
            )
        except ProviderError:
            breaker.record_failure()
            raise
        breaker.record_success()
        return result

    def circuit_state(self, provider_name: str) -> State:
        breaker = self._breakers.get(provider_name)
        return breaker.state if breaker else "closed"


def prompt_hash(prompt: str) -> str:
    return hashlib.sha256(prompt.encode()).hexdigest()


def validate_structured_output(payload: dict, required_keys: tuple[str, ...]) -> None:
    """Minimal structured-output contract check shared by callers that need a
    typed shape back from a completion (e.g. JSON-mode tasks), not just free text."""
    missing = [k for k in required_keys if k not in payload]
    if missing:
        raise ProviderOutputError(f"Missing required keys in structured output: {missing}")
