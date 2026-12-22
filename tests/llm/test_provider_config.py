"""Stage 6: onboarding/Settings-facing provider configuration — register,
test, and remove a provider at runtime, with secrets kept out of the regular
config/SQLite path. Uses an in-memory fake credential store throughout, never
the real OS keyring, so tests stay isolated and don't touch the machine's
actual secret storage."""

from __future__ import annotations

from cairn.core.exceptions import BrokeJError, LocalityError
from cairn.llm.service import LLMService
from cairn.runtime import Runtime
from cairn.tui.provider_sync import apply_persisted_providers
from cairn.tui.workspace import ProviderEntry, WorkspaceConfig


class _FakeCredentialStore:
    def __init__(self) -> None:
        self._data: dict[str, str] = {}

    def set(self, key: str, value: str) -> None:
        self._data[key] = value

    def get(self, key: str) -> str | None:
        return self._data.get(key)

    def delete(self, key: str) -> None:
        self._data.pop(key, None)


def _llm_with_fake_store(runtime: Runtime) -> tuple[LLMService, _FakeCredentialStore]:
    store = _FakeCredentialStore()
    service = LLMService(runtime.factory, runtime.settings, credential_store=store)
    return service, store


def test_configure_local_provider_registers_it(runtime: Runtime) -> None:
    llm, _ = _llm_with_fake_store(runtime)
    llm.configure_local_provider(base_url="http://127.0.0.1:11434/v1", model="llama3")
    assert "local" in llm.providers
    assert llm.providers["local"].provider_type == "local"


def test_configure_local_provider_rejects_non_loopback_endpoint(runtime: Runtime) -> None:
    llm, _ = _llm_with_fake_store(runtime)
    try:
        llm.configure_local_provider(base_url="http://evil.example.com/v1", model="llama3")
        raised = False
    except LocalityError:
        raised = True
    assert raised
    assert "local" not in llm.providers


def test_configure_hosted_provider_stores_key_via_credential_store_not_elsewhere(
    runtime: Runtime,
) -> None:
    llm, store = _llm_with_fake_store(runtime)
    llm.configure_hosted_provider(
        name="my-provider",
        base_url="https://api.example.invalid/v1",
        model="m",
        api_key="sk-secret",
    )
    assert "my-provider" in llm.providers
    assert store.get("hosted:my-provider:api_key") == "sk-secret"
    assert llm.get_stored_hosted_api_key("my-provider") == "sk-secret"


def test_remove_provider_clears_registration_credential_and_consent(runtime: Runtime) -> None:
    llm, store = _llm_with_fake_store(runtime)
    llm.configure_hosted_provider(
        name="my-provider",
        base_url="https://api.example.invalid/v1",
        model="m",
        api_key="sk-secret",
    )
    llm.grant_consent("my-provider")
    llm.remove_provider("my-provider")
    assert "my-provider" not in llm.providers
    assert store.get("hosted:my-provider:api_key") is None
    assert all(not c["active"] for c in llm.list_consents() if c["provider"] == "my-provider")


def test_test_connectivity_reports_health_for_configured_provider(runtime: Runtime) -> None:
    llm, _ = _llm_with_fake_store(runtime)
    llm.configure_local_provider(base_url="http://127.0.0.1:11434/v1", model="llama3")
    health = llm.test_connectivity("local")
    assert health.provider == "local"
    # No real Ollama server running in tests -- unreachable is the expected,
    # non-crashing outcome; the point is the call completes and reports.
    assert health.available is False
    assert health.error is not None


def test_test_connectivity_rejects_unknown_provider(runtime: Runtime) -> None:
    llm, _ = _llm_with_fake_store(runtime)
    raised = False
    try:
        llm.test_connectivity("not-configured")
    except BrokeJError:
        raised = True
    assert raised


def test_apply_persisted_providers_replays_local_and_hosted_entries(runtime: Runtime) -> None:
    llm, store = _llm_with_fake_store(runtime)
    store.set("hosted:acme:api_key", "sk-stored")
    config = WorkspaceConfig(
        llm_providers=[
            ProviderEntry(
                kind="local", name="local", base_url="http://127.0.0.1:11434/v1", model="llama3"
            ),
            ProviderEntry(
                kind="hosted", name="acme", base_url="https://api.acme.invalid/v1", model="m"
            ),
        ]
    )
    apply_persisted_providers(llm, config)
    assert "local" in llm.providers
    assert "acme" in llm.providers


def test_apply_persisted_providers_skips_hosted_entry_with_no_stored_key(
    runtime: Runtime,
) -> None:
    llm, _ = _llm_with_fake_store(runtime)
    config = WorkspaceConfig(
        llm_providers=[
            ProviderEntry(
                kind="hosted", name="acme", base_url="https://api.acme.invalid/v1", model="m"
            ),
        ]
    )
    apply_persisted_providers(llm, config)
    assert "acme" not in llm.providers
