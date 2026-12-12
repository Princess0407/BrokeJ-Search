"""Contract tests for both OpenAI-compatible providers against a mocked
transport — no real network call, no real credentials, both local and
"hosted" adapters exercised through the same protocol contract."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from cairn.core.exceptions import (
    LocalityError,
    ProviderAuthError,
    ProviderOutputError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from cairn.llm.providers.hosted_openai_compatible import HostedOpenAICompatibleProvider
from cairn.llm.providers.local_openai import LocalOpenAICompatibleProvider
from cairn.llm.schemas import InferenceRequest


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _chat_response(text: str = "hello") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        },
    )


def _request(privacy_class: str = "public", prompt: str = "hi") -> InferenceRequest:
    return InferenceRequest(task_type="text_completion", privacy_class=privacy_class, prompt=prompt)


def test_local_provider_completes_against_mock_transport() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        return _chat_response("mocked completion")

    provider = LocalOpenAICompatibleProvider(
        base_url="http://127.0.0.1:11434/v1", model="test-model", client=_client(handler)
    )
    response = asyncio.run(provider.complete(_request("personal")))
    assert response.text == "mocked completion"
    assert response.provider == "local"
    assert response.usage_prompt_tokens == 3


def test_local_provider_refuses_public_endpoint_without_override() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return _chat_response()

    with pytest.raises(LocalityError):
        LocalOpenAICompatibleProvider(
            base_url="http://93.184.216.34/v1", model="m", client=_client(handler)
        )


def test_local_provider_override_allows_public_endpoint() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return _chat_response()

    provider = LocalOpenAICompatibleProvider(
        base_url="http://93.184.216.34/v1",
        model="m",
        client=_client(handler),
        allow_non_loopback=True,
    )
    assert provider.locality == "public"


def test_hosted_provider_sends_bearer_auth() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("Authorization")
        return _chat_response("hosted reply")

    provider = HostedOpenAICompatibleProvider(
        name="hosted-test",
        base_url="https://api.example.invalid/v1",
        model="gpt-test",
        api_key="sk-test-key",
        client=_client(handler),
    )
    response = asyncio.run(provider.complete(_request()))
    assert response.text == "hosted reply"
    assert seen["auth"] == "Bearer sk-test-key"


def test_hosted_provider_auth_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid key"})

    provider = HostedOpenAICompatibleProvider(
        name="hosted-test",
        base_url="https://api.example.invalid/v1",
        model="m",
        api_key="bad",
        client=_client(handler),
    )
    with pytest.raises(ProviderAuthError):
        asyncio.run(provider.complete(_request()))


def test_hosted_provider_rate_limit_exhausts_retries_then_raises() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(429, headers={"Retry-After": "0"}, json={"error": "rate limited"})

    provider = HostedOpenAICompatibleProvider(
        name="hosted-test",
        base_url="https://api.example.invalid/v1",
        model="m",
        api_key="k",
        client=_client(handler),
    )
    with pytest.raises(ProviderRateLimitError):
        asyncio.run(provider.complete(_request()))
    assert calls["n"] == 3  # max_attempts default


def test_hosted_provider_retries_transient_5xx_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 2:
            return httpx.Response(503, json={"error": "unavailable"})
        return _chat_response("recovered")

    provider = HostedOpenAICompatibleProvider(
        name="hosted-test",
        base_url="https://api.example.invalid/v1",
        model="m",
        api_key="k",
        client=_client(handler),
    )
    response = asyncio.run(provider.complete(_request()))
    assert response.text == "recovered"
    assert calls["n"] == 2


def test_hosted_provider_timeout_raises_provider_timeout_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    provider = HostedOpenAICompatibleProvider(
        name="hosted-test",
        base_url="https://api.example.invalid/v1",
        model="m",
        api_key="k",
        client=_client(handler),
    )
    with pytest.raises(ProviderTimeoutError):
        asyncio.run(provider.complete(_request()))


def test_malformed_structured_output_raises_provider_output_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"not_choices": []})

    provider = HostedOpenAICompatibleProvider(
        name="hosted-test",
        base_url="https://api.example.invalid/v1",
        model="m",
        api_key="k",
        client=_client(handler),
    )
    with pytest.raises(ProviderOutputError):
        asyncio.run(provider.complete(_request()))


def test_non_json_response_raises_provider_output_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not json at all")

    provider = HostedOpenAICompatibleProvider(
        name="hosted-test",
        base_url="https://api.example.invalid/v1",
        model="m",
        api_key="k",
        client=_client(handler),
    )
    with pytest.raises(ProviderOutputError):
        asyncio.run(provider.complete(_request()))


def test_embed_contract() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        n = len(payload["input"])
        return httpx.Response(
            200, json={"data": [{"embedding": [0.1, 0.2, 0.3]} for _ in range(n)]}
        )

    provider = HostedOpenAICompatibleProvider(
        name="hosted-test",
        base_url="https://api.example.invalid/v1",
        model="m",
        api_key="k",
        client=_client(handler),
    )
    result = asyncio.run(provider.embed(["a", "b"]))
    assert result.dimension == 3
    assert len(result.vectors) == 2


def test_malformed_embedding_response_raises_provider_output_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": []})

    provider = HostedOpenAICompatibleProvider(
        name="hosted-test",
        base_url="https://api.example.invalid/v1",
        model="m",
        api_key="k",
        client=_client(handler),
    )
    with pytest.raises(ProviderOutputError):
        asyncio.run(provider.embed(["a"]))
