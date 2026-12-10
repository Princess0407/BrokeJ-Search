from __future__ import annotations

import httpx

from cairn.llm.providers.openai_compatible import OpenAICompatibleProvider


class HostedOpenAICompatibleProvider(OpenAICompatibleProvider):
    """One generic hosted adapter for any OpenAI-Chat-Completions-compatible
    hosted API. Requires an explicit API key — never a pooled/shared key — and
    is only ever dispatched to after router-level consent is confirmed."""

    provider_type = "remote"

    def __init__(
        self, name: str, base_url: str, model: str, api_key: str, client: httpx.AsyncClient
    ) -> None:
        super().__init__(name=name, base_url=base_url, model=model, client=client, api_key=api_key)
