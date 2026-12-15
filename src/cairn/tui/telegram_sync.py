"""Re-applies a persisted Telegram connection into a live `NotificationService`
at startup, mirroring `provider_sync.py`'s pattern exactly: the service layer
knows nothing about `WorkspaceConfig`; the TUI is the only orchestrator."""

from __future__ import annotations

from cairn.llm.credential_store import CredentialStore
from cairn.notifications.adapters import CategoryFilteredAdapter
from cairn.notifications.service import NotificationService
from cairn.notifications.telegram import CATEGORY_KINDS, TelegramClient, TelegramNotificationAdapter
from cairn.tui.workspace import WorkspaceConfig

_TOKEN_KEY = "telegram:bot_token"


def apply_persisted_telegram(
    notifications: NotificationService, config: WorkspaceConfig, credentials: CredentialStore
) -> None:
    if not config.telegram_chat_id:
        return
    token = credentials.get(_TOKEN_KEY)
    if not token:
        return
    inner = TelegramNotificationAdapter(TelegramClient(token), chat_id=config.telegram_chat_id)
    notifications.adapter = CategoryFilteredAdapter(
        inner, is_kind_enabled=lambda kind: _category_enabled(config, kind)
    )


def _category_enabled(config: WorkspaceConfig, kind: str) -> bool:
    for category, kinds in CATEGORY_KINDS.items():
        if kind in kinds:
            return config.notification_categories.get(category, True)
    return True
