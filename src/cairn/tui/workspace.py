"""Local workspace configuration: the one small on-disk file (never a second
database, never the user's resume/DB) that remembers the selected theme and
onboarding progress across launches. Lives next to the sqlite database at
`Settings.workspace_config_path` ("./data/workspace.json" by default), the
same local-relative convention `database_url`/`source_storage` already use.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from cairn.core.config import Settings
from cairn.tui.theme import DEFAULT_THEME_NAME


@dataclass
class ProviderEntry:
    """Non-secret provider metadata only — the hosted API key itself lives in
    the OS credential store (see `cairn.llm.credential_store`), never here."""

    kind: str  # "local" | "hosted" | "custom"
    name: str
    base_url: str
    model: str
    api_key_set: bool = False
    # Lower number = tried first when no task assignment names a provider
    # explicitly and the request didn't pin one either. See LLMRouter.
    priority: int = 100


@dataclass
class WorkspaceConfig:
    theme: str = DEFAULT_THEME_NAME
    onboarding_complete: bool = False
    # Resumable position in the onboarding flow (e.g. "welcome", "theme",
    # "provider", "resume", "preferences", "sources") so an interrupted
    # onboarding picks up where it left off instead of restarting.
    onboarding_step: str = "welcome"
    llm_providers: list[ProviderEntry] = field(default_factory=list)
    # Settings -> Workspace identity/preferences (Stage 3 of the UI design
    # migration programme) -- local-only, no account, same as everything
    # else in this file.
    workspace_name: str = "Default Workspace"
    default_location: str = ""
    # task_type ("text_completion" | "embedding") -> provider name. Only
    # consulted when a caller doesn't pin an explicit provider; priority
    # order is the fallback when a task has no assignment. See LLMRouter.
    task_assignments: dict[str, str] = field(default_factory=dict)
    # Telegram (Stage 5) -- the bot token itself lives in the OS credential
    # store (same `CredentialStore` the LLM providers use, key
    # "telegram:bot_token"), never here. `telegram_chat_id` is the verified
    # chat to deliver to; it's only set once `TelegramLinkingService.check_linking`
    # has actually confirmed it, never from a username alone.
    telegram_bot_username: str | None = None
    telegram_chat_id: str | None = None
    # kind -> enabled. Keys are the categories `_KIND_LABELS`
    # (`cairn.notifications.telegram`) knows how to summarize; unlisted kinds
    # (e.g. today's only real producer, "discovery_run_had_failures") default
    # to enabled.
    notification_categories: dict[str, bool] = field(
        default_factory=lambda: {
            "strong_match": True,
            "manual_review": True,
            "new_opportunity": True,
            "daily_digest": True,
            "application_reminder": True,
            "resume_review_reminder": True,
            "background_failure": True,
        }
    )


def load_workspace_config(settings: Settings) -> WorkspaceConfig:
    path = settings.workspace_config_path
    if not path.exists():
        return WorkspaceConfig()
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return WorkspaceConfig()
    return WorkspaceConfig(
        theme=data.get("theme", DEFAULT_THEME_NAME),
        onboarding_complete=bool(data.get("onboarding_complete", False)),
        onboarding_step=data.get("onboarding_step", "welcome"),
        llm_providers=[ProviderEntry(**entry) for entry in data.get("llm_providers", [])],
        workspace_name=data.get("workspace_name", "Default Workspace"),
        default_location=data.get("default_location", ""),
        task_assignments=dict(data.get("task_assignments", {})),
        telegram_bot_username=data.get("telegram_bot_username"),
        telegram_chat_id=data.get("telegram_chat_id"),
        notification_categories=dict(
            data.get("notification_categories") or WorkspaceConfig().notification_categories
        ),
    )


def save_workspace_config(settings: Settings, config: WorkspaceConfig) -> None:
    path = settings.workspace_config_path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(asdict(config), indent=2))
    tmp.replace(path)
