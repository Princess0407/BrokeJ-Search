"""Re-applies persisted LLM provider configuration (non-secret metadata from
`WorkspaceConfig`, secrets from the OS credential store) into a live
`LLMService` at startup. `LLMService` itself knows nothing about the
workspace config file — this keeps the TUI as the orchestrator and the
service as the only place with P4 business logic (ADR-001)."""

from __future__ import annotations

from cairn.llm.service import LLMService
from cairn.tui.workspace import WorkspaceConfig


def apply_persisted_providers(llm: LLMService, config: WorkspaceConfig) -> None:
    for entry in config.llm_providers:
        if entry.kind == "local":
            llm.configure_local_provider(base_url=entry.base_url, model=entry.model)
        elif entry.kind == "hosted":
            api_key = llm.get_stored_hosted_api_key(entry.name)
            if api_key:
                llm.configure_hosted_provider(
                    name=entry.name, base_url=entry.base_url, model=entry.model, api_key=api_key
                )
        elif entry.kind == "custom":
            llm.configure_custom_provider(
                name=entry.name,
                base_url=entry.base_url,
                model=entry.model,
                api_key=llm.get_stored_hosted_api_key(entry.name),
            )
        if entry.name in llm.providers:
            llm.set_priority(entry.name, entry.priority)
    for task_type, provider_name in config.task_assignments.items():
        if provider_name in llm.providers:
            llm.set_task_assignment(task_type, provider_name)
