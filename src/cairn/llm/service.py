from __future__ import annotations

import asyncio
import time

import httpx
from sqlalchemy import select

from cairn.core.config import Settings
from cairn.core.exceptions import ProviderError
from cairn.database import SessionFactory
from cairn.database.models import LlmAttribution, LlmProviderConsent, new_id, utcnow
from cairn.llm.credential_store import CredentialStore, SystemKeyringStore
from cairn.llm.providers.base import InferenceProvider
from cairn.llm.providers.hosted_openai_compatible import HostedOpenAICompatibleProvider
from cairn.llm.providers.local_openai import LocalOpenAICompatibleProvider
from cairn.llm.router import LLMRouter, prompt_hash
from cairn.llm.schemas import InferenceRequest, InferenceResponse, ProviderHealth


class LLMService:
    """Driving-adapter-facing entry point for P4. CLI/API/TUI call this, never
    the router or a provider directly — mirrors the pattern already used by
    every other *Service in this codebase (ApplicationService, etc.)."""

    def __init__(
        self,
        factory: SessionFactory,
        settings: Settings,
        credential_store: CredentialStore | None = None,
    ) -> None:
        self.factory = factory
        self.settings = settings
        self._client = httpx.AsyncClient(timeout=settings.http_timeout_seconds)
        self._credentials: CredentialStore = credential_store or SystemKeyringStore()
        self.providers: dict[str, InferenceProvider] = self._build_providers()
        self.router = LLMRouter(self.providers, is_consented=self._is_consented)

    # --- routing: priority and per-task provider assignment ---
    # In-memory only; the TUI layer (provider_sync.py, matching the existing
    # non-secret-metadata pattern) is responsible for persisting and
    # replaying these across restarts, same as provider configuration itself.

    def set_priority(self, name: str, priority: int) -> None:
        if name not in self.providers:
            raise ProviderError(f"Provider {name!r} is not configured")
        self.router.set_priority(name, priority)

    def get_priorities(self) -> dict[str, int]:
        return dict(self.router.priorities)

    def set_task_assignment(self, task_type: str, provider_name: str | None) -> None:
        if provider_name is not None and provider_name not in self.providers:
            raise ProviderError(f"Provider {provider_name!r} is not configured")
        self.router.set_task_assignment(task_type, provider_name)

    def get_task_assignments(self) -> dict[str, str]:
        return dict(self.router.task_assignments)

    def _build_providers(self) -> dict[str, InferenceProvider]:
        providers: dict[str, InferenceProvider] = {}
        s = self.settings
        if s.llm_local_base_url and s.llm_local_model:
            providers["local"] = LocalOpenAICompatibleProvider(
                base_url=s.llm_local_base_url, model=s.llm_local_model, client=self._client
            )
        if s.llm_hosted_base_url and s.llm_hosted_model and s.llm_hosted_api_key:
            name = s.llm_hosted_provider_name
            providers[name] = HostedOpenAICompatibleProvider(
                name=name,
                base_url=s.llm_hosted_base_url,
                model=s.llm_hosted_model,
                api_key=s.llm_hosted_api_key.get_secret_value(),
                client=self._client,
            )
        return providers

    # --- consent ---

    def _is_consented(self, provider: str) -> bool:
        with self.factory() as session:
            row = session.scalar(
                select(LlmProviderConsent).where(LlmProviderConsent.provider == provider)
            )
            return row is not None and row.revoked_at is None

    def grant_consent(self, provider: str) -> None:
        if provider not in self.providers:
            raise ProviderError(f"Provider {provider!r} is not configured")
        with self.factory.begin() as session:
            row = session.scalar(
                select(LlmProviderConsent).where(LlmProviderConsent.provider == provider)
            )
            now = utcnow()
            if row:
                row.revoked_at = None
                row.consented_at = now
                row.disclosure_acknowledged_at = now
            else:
                session.add(
                    LlmProviderConsent(
                        id=new_id(),
                        provider=provider,
                        disclosure_acknowledged_at=now,
                        consented_at=now,
                    )
                )

    def revoke_consent(self, provider: str) -> None:
        with self.factory.begin() as session:
            row = session.scalar(
                select(LlmProviderConsent).where(LlmProviderConsent.provider == provider)
            )
            if row:
                row.revoked_at = utcnow()

    def list_consents(self) -> list[dict[str, object]]:
        with self.factory() as session:
            rows = list(session.scalars(select(LlmProviderConsent)))
            return [
                {
                    "provider": r.provider,
                    "active": r.revoked_at is None,
                    "consented_at": r.consented_at.isoformat(),
                    "revoked_at": r.revoked_at.isoformat() if r.revoked_at else None,
                }
                for r in rows
            ]

    # --- dispatch ---

    def complete(
        self, request: InferenceRequest, subject_type: str, subject_id: str
    ) -> InferenceResponse:
        response, cached = asyncio.run(self.router.complete(request))
        with self.factory.begin() as session:
            session.add(
                LlmAttribution(
                    id=new_id(),
                    subject_type=subject_type,
                    subject_id=subject_id,
                    provider=response.provider,
                    model=response.model,
                    task_type=request.task_type,
                    privacy_class=request.privacy_class,
                    prompt_hash=prompt_hash(request.prompt),
                    cached=cached,
                    usage_prompt_tokens=response.usage_prompt_tokens,
                    usage_completion_tokens=response.usage_completion_tokens,
                    latency_ms=response.latency_ms,
                )
            )
        return response

    def doctor(self) -> list[ProviderHealth]:
        """Report provider health without exposing secrets — never includes
        the API key, base URL credentials, or raw error bodies that might
        embed them; only provider name, type, and a short error class."""
        return [self._health_for(name, provider) for name, provider in self.providers.items()]

    def test_connectivity(self, name: str) -> ProviderHealth:
        """Onboarding/Settings-facing: check one provider right now, e.g.
        after the candidate just entered a key or endpoint."""
        if name not in self.providers:
            raise ProviderError(f"Provider {name!r} is not configured")
        return self._health_for(name, self.providers[name])

    def _health_for(self, name: str, provider: InferenceProvider) -> ProviderHealth:
        consented = provider.provider_type != "remote" or self._is_consented(name)
        available = False
        error: str | None = None
        latency_ms: int | None = None
        try:
            started = time.monotonic()
            asyncio.run(asyncio.wait_for(provider.health_check(), timeout=5.0))
            latency_ms = int((time.monotonic() - started) * 1000)
            available = True
        except Exception as exc:  # noqa: BLE001 — summarized, not re-raised
            error = type(exc).__name__
        return ProviderHealth(
            provider=name,
            provider_type=provider.provider_type,
            configured=True,
            consented=consented,
            available=available,
            latency_ms=latency_ms,
            error=error,
            circuit_state=self.router.circuit_state(name),
        )

    # --- onboarding/Settings-facing provider configuration ---
    # Each mutates `self.providers` in place (the same dict object the router
    # already holds, so no router rebuild is needed). Non-secret metadata
    # (name/base_url/model) is the caller's (TUI layer's) responsibility to
    # persist for the next launch — only the API key itself goes through the
    # OS credential store here, never config.toml/SQLite/logs.

    def configure_local_provider(self, base_url: str, model: str) -> None:
        """No-LLM mode is the default; this registers an optional local
        inference endpoint (Ollama/LM Studio/llama.cpp or another
        OpenAI-compatible loopback server). Raises `LocalityError` if the
        endpoint isn't loopback/RFC 1918 — candidate data must not leave the
        workstation for a "local" provider."""
        self.providers["local"] = LocalOpenAICompatibleProvider(
            base_url=base_url, model=model, client=self._client
        )

    def configure_hosted_provider(self, name: str, base_url: str, model: str, api_key: str) -> None:
        """A configured key is not blanket consent — `grant_consent(name)` is
        a separate, explicit step the caller must still take before this
        provider is ever dispatched to."""
        self._credentials.set(f"hosted:{name}:api_key", api_key)
        self.providers[name] = HostedOpenAICompatibleProvider(
            name=name,
            base_url=base_url,
            model=model,
            api_key=api_key,
            client=self._client,
        )

    def configure_custom_provider(
        self, name: str, base_url: str, model: str, api_key: str | None
    ) -> None:
        """A custom OpenAI-compatible endpoint: like a hosted provider, but
        the API key is optional (many self-hosted/LAN deployments have none).
        Still treated as `provider_type == "remote"` -- consent and the
        privacy-class gate still apply, since "custom" doesn't imply
        "on this workstation" the way the dedicated local provider does."""
        if api_key:
            self._credentials.set(f"hosted:{name}:api_key", api_key)
        else:
            self._credentials.delete(f"hosted:{name}:api_key")
        self.providers[name] = HostedOpenAICompatibleProvider(
            name=name,
            base_url=base_url,
            model=model,
            api_key=api_key or "",
            client=self._client,
        )

    def remove_provider(self, name: str) -> None:
        self.providers.pop(name, None)
        self._credentials.delete(f"hosted:{name}:api_key")
        self.revoke_consent(name)
        self.router.forget_provider(name)

    def get_stored_hosted_api_key(self, name: str) -> str | None:
        """For the TUI layer to re-register a previously-configured hosted
        provider at startup, without reaching into `_credentials` directly."""
        return self._credentials.get(f"hosted:{name}:api_key")
