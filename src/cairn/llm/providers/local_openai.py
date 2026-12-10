from __future__ import annotations

import httpx

from cairn.core.exceptions import LocalityError
from cairn.llm.locality import classify_host
from cairn.llm.providers.openai_compatible import OpenAICompatibleProvider


class LocalOpenAICompatibleProvider(OpenAICompatibleProvider):
    """Local-mode provider (Ollama/vLLM/LM Studio or similar). No candidate
    data leaves the workstation for a loopback endpoint. An RFC 1918 endpoint
    is a different machine on the LAN; a public endpoint is refused unless the
    caller explicitly overrides — the warning itself is never suppressible by
    configuration, only by an explicit per-call override argument."""

    provider_type = "local"

    def __init__(
        self,
        base_url: str,
        model: str,
        client: httpx.AsyncClient,
        allow_non_loopback: bool = False,
    ) -> None:
        locality = classify_host(base_url)
        if locality == "public" and not allow_non_loopback:
            raise LocalityError(
                f"Local-mode endpoint {base_url!r} does not resolve to loopback or an "
                "RFC 1918 private range. Candidate data would leave this workstation. "
                "Pass allow_non_loopback=True to proceed anyway."
            )
        self.locality = locality
        super().__init__(name="local", base_url=base_url, model=model, client=client)
