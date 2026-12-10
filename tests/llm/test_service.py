"""LLMService: consent persistence, attribution recording, and secret-safe
doctor reporting. Uses the real `runtime` fixture (on-disk SQLite) but swaps
in a fake in-process provider for the dispatch test, so no real network call
is ever made."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import select

from alembic import command
from cairn.core.config import Settings, get_settings
from cairn.core.exceptions import ProviderError
from cairn.database.models import LlmAttribution
from cairn.llm.router import LLMRouter
from cairn.llm.schemas import EmbeddingResult, InferenceRequest, InferenceResponse
from cairn.runtime import Runtime, create_runtime

_ROOT = Path(__file__).resolve().parents[2]


class _FakeProvider:
    name = "hosted-test"
    provider_type = "remote"
    model = "fake-model"

    async def complete(self, request: InferenceRequest) -> InferenceResponse:
        return InferenceResponse(
            text="fake reply", provider=self.name, model=self.model, latency_ms=5
        )

    async def embed(self, texts: list[str]) -> EmbeddingResult:
        return EmbeddingResult(
            vectors=[[0.1]] * len(texts),
            provider=self.name,
            model=self.model,
            dimension=1,
            latency_ms=1,
        )

    async def health_check(self) -> bool:
        return True


@pytest.fixture
def hosted_runtime(tmp_path: Path) -> Iterator[Runtime]:
    """A runtime with a hosted provider configured (fake base URL/key — never
    actually dialed in these tests) so consent and doctor flows have a
    provider to operate on."""
    database_url = f"sqlite:///{tmp_path / 'llm_test.db'}"
    env_overrides = {
        "CAIRN_DATABASE_URL": database_url,
        "CAIRN_LLM_HOSTED_BASE_URL": "https://api.example.invalid/v1",
        "CAIRN_LLM_HOSTED_MODEL": "m",
        "CAIRN_LLM_HOSTED_API_KEY": "sk-super-secret-value",
        "CAIRN_LLM_HOSTED_PROVIDER_NAME": "hosted-test",
    }
    previous = {key: os.environ.get(key) for key in env_overrides}
    os.environ.update(env_overrides)
    get_settings.cache_clear()
    config = Config(str(_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(_ROOT / "alembic"))
    command.upgrade(config, "head")
    settings = Settings(source_storage=tmp_path / "sources")
    value = create_runtime(settings)
    yield value
    value.engine.dispose()
    for key, old_value in previous.items():
        if old_value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = old_value
    get_settings.cache_clear()


def test_grant_consent_rejects_unconfigured_provider(runtime: Runtime) -> None:
    with pytest.raises(ProviderError):
        runtime.llm.grant_consent("does-not-exist")


def test_consent_grant_list_revoke_round_trip(hosted_runtime: Runtime) -> None:
    assert "hosted-test" in hosted_runtime.llm.providers

    hosted_runtime.llm.grant_consent("hosted-test")
    consents = hosted_runtime.llm.list_consents()
    assert consents[0]["provider"] == "hosted-test"
    assert consents[0]["active"] is True

    hosted_runtime.llm.revoke_consent("hosted-test")
    consents = hosted_runtime.llm.list_consents()
    assert consents[0]["active"] is False


def test_doctor_reports_no_secrets_in_output(hosted_runtime: Runtime) -> None:
    results = hosted_runtime.llm.doctor()
    dumped = str([r.model_dump() for r in results])
    assert "sk-super-secret-value" not in dumped
    assert "api.example.invalid" not in dumped


def test_complete_records_attribution_without_prompt_or_response_text(runtime: Runtime) -> None:
    fake = _FakeProvider()
    runtime.llm.router = LLMRouter({"hosted-test": fake}, is_consented=lambda name: True)
    request = InferenceRequest(
        task_type="text_completion", privacy_class="personal", prompt="secret candidate detail"
    )
    response = runtime.llm.complete(request, subject_type="test_subject", subject_id="abc123")
    assert response.text == "fake reply"

    with runtime.factory() as session:
        rows = list(session.scalars(select(LlmAttribution)))
    assert len(rows) == 1
    row = rows[0]
    assert row.subject_type == "test_subject"
    assert row.subject_id == "abc123"
    assert row.provider == "hosted-test"
    assert row.cached is False
    # The attribution row never stores prompt or response text, only a hash.
    assert row.prompt_hash != "secret candidate detail"
    assert len(row.prompt_hash) == 64
