from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from cairn.core.exceptions import (
    ProviderAuthError,
    ProviderOutputError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from cairn.core.http import retry_after_seconds
from cairn.llm.providers.base import InferenceProvider
from cairn.llm.schemas import EmbeddingResult, InferenceRequest, InferenceResponse


class OpenAICompatibleProvider(InferenceProvider):
    """Shared client for any OpenAI-Chat-Completions-shaped endpoint: the local
    adapter (Ollama/vLLM/LM Studio) and a hosted provider both speak this
    protocol. Subclasses only differ in auth headers and locality rules."""

    def __init__(
        self,
        name: str,
        base_url: str,
        model: str,
        client: httpx.AsyncClient,
        api_key: str | None = None,
        max_attempts: int = 3,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._client = client
        self._api_key = api_key
        self.max_attempts = max_attempts
        self._sleep = sleep

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        last_exc: Exception | None = None
        for attempt in range(self.max_attempts):
            try:
                response = await self._client.post(
                    f"{self.base_url}{path}", json=payload, headers=self._headers()
                )
            except httpx.TimeoutException as exc:
                last_exc = exc
                if attempt + 1 == self.max_attempts:
                    raise ProviderTimeoutError(f"{self.name} timed out") from exc
                await self._sleep(0.2 * (2**attempt))
                continue
            except httpx.RequestError as exc:
                last_exc = exc
                if attempt + 1 == self.max_attempts:
                    raise ProviderTimeoutError(f"{self.name} network error") from exc
                await self._sleep(0.2 * (2**attempt))
                continue

            if response.status_code == 401 or response.status_code == 403:
                raise ProviderAuthError(f"{self.name} rejected credentials")
            if response.status_code == 429:
                if attempt + 1 == self.max_attempts:
                    raise ProviderRateLimitError(f"{self.name} rate limited")
                delay = retry_after_seconds(response.headers.get("Retry-After")) or (
                    0.2 * (2**attempt)
                )
                await self._sleep(delay)
                continue
            if response.status_code >= 500:
                if attempt + 1 == self.max_attempts:
                    raise ProviderTimeoutError(f"{self.name} server error {response.status_code}")
                await self._sleep(0.2 * (2**attempt))
                continue
            if response.status_code >= 400:
                raise ProviderOutputError(
                    f"{self.name} returned HTTP {response.status_code}: {response.text[:200]}"
                )
            try:
                return response.json()
            except ValueError as exc:
                raise ProviderOutputError(f"{self.name} returned non-JSON response") from exc
        raise ProviderTimeoutError(f"{self.name} exhausted retries") from last_exc

    async def complete(self, request: InferenceRequest) -> InferenceResponse:
        started = time.monotonic()
        body = await self._post(
            "/chat/completions",
            {
                "model": self.model,
                "messages": [{"role": "user", "content": request.prompt}],
                "max_tokens": request.max_tokens,
                "temperature": request.temperature,
            },
        )
        latency_ms = int((time.monotonic() - started) * 1000)
        try:
            choices = body["choices"]
            text = choices[0]["message"]["content"]
            if not isinstance(text, str):
                raise TypeError
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderOutputError(
                f"{self.name} response missing expected choices[0].message.content"
            ) from exc
        usage = body.get("usage") or {}
        return InferenceResponse(
            text=text,
            provider=self.name,
            model=self.model,
            usage_prompt_tokens=usage.get("prompt_tokens"),
            usage_completion_tokens=usage.get("completion_tokens"),
            latency_ms=latency_ms,
        )

    async def embed(self, texts: list[str]) -> EmbeddingResult:
        started = time.monotonic()
        body = await self._post("/embeddings", {"model": self.model, "input": texts})
        latency_ms = int((time.monotonic() - started) * 1000)
        try:
            data = body["data"]
            vectors = [row["embedding"] for row in data]
            if not vectors or not all(isinstance(v, list) for v in vectors):
                raise TypeError
        except (KeyError, TypeError) as exc:
            raise ProviderOutputError(f"{self.name} embedding response malformed") from exc
        return EmbeddingResult(
            vectors=vectors,
            provider=self.name,
            model=self.model,
            dimension=len(vectors[0]),
            latency_ms=latency_ms,
        )

    async def health_check(self) -> bool:
        await self._post(
            "/chat/completions",
            {
                "model": self.model,
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 1,
            },
        )
        return True
