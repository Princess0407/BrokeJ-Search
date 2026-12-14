"""Real Telegram Bot API integration (Stage 5 of the UI design migration):
bot-token validation, a short-lived single-use chat-linking code/deep link,
a test-send, and the delivery adapter the notification outbox dispatches
through. No webhook is required -- linking and delivery both poll/call the
Bot API directly, which is enough for this local-first, single-workstation
tool. The bot token never appears in a log line or an exception message."""

from __future__ import annotations

import secrets
import time
from typing import Any

import httpx

from cairn.core.exceptions import TelegramError
from cairn.database.models import NotificationOutboxEntry
from cairn.notifications.adapters import NotificationAdapter

_API_BASE = "https://api.telegram.org"
_LINK_CODE_TTL_SECONDS = 600
_GET_UPDATES_TIMEOUT = 5.0


class TelegramClient:
    """Thin wrapper over the three Bot API calls this feature needs. Sync,
    not async -- `NotificationAdapter.send()` (the outbox's dispatch
    contract) is a sync call, and linking is a short, one-off UI action, not
    something worth a second async client just for this module."""

    def __init__(self, token: str, client: httpx.Client | None = None) -> None:
        self._token = token
        self._client = client or httpx.Client(timeout=10.0)

    def _call(self, method: str, **params: Any) -> dict[str, Any]:
        try:
            response = self._client.post(f"{_API_BASE}/bot{self._token}/{method}", json=params)
        except httpx.RequestError as exc:
            raise TelegramError(f"Could not reach Telegram ({type(exc).__name__})") from exc
        if response.status_code == 401:
            raise TelegramError("Telegram rejected this bot token")
        try:
            body = response.json()
        except ValueError as exc:
            raise TelegramError("Telegram returned a non-JSON response") from exc
        if not body.get("ok"):
            raise TelegramError(f"Telegram API error: {body.get('description', 'unknown error')}")
        result = body.get("result")
        return result if isinstance(result, dict) else {"items": result}

    def get_me(self) -> dict[str, Any]:
        return self._call("getMe")

    def get_updates(self, offset: int | None = None) -> list[dict[str, Any]]:
        params = {"timeout": 0, "allowed_updates": ["message"]}
        if offset is not None:
            params["offset"] = offset
        return list(self._call("getUpdates", **params).get("items") or [])

    def send_message(self, chat_id: str, text: str) -> None:
        self._call("sendMessage", chat_id=chat_id, text=text)


class TelegramLinkingService:
    """Owns the linking-code lifecycle: generate, hand out a deep link, poll
    for the matching `/start <code>` the user's tap sends, and confirm by
    chat ID -- never by username, which isn't enough to message someone who
    hasn't started a conversation with the bot."""

    def __init__(self, client: TelegramClient) -> None:
        self._client = client
        self._bot_username: str | None = None
        self._pending_codes: dict[str, float] = {}

    def validate_bot(self) -> dict[str, Any]:
        """Raises TelegramError if the token is invalid. Returns the bot's
        public identity (username/first_name/id) -- never the token."""
        info = self._client.get_me()
        self._bot_username = info.get("username")
        return info

    def generate_linking_code(self) -> tuple[str, str]:
        if not self._bot_username:
            self.validate_bot()
        code = secrets.token_hex(4)
        self._pending_codes[code] = time.monotonic() + _LINK_CODE_TTL_SECONDS
        deep_link = f"https://t.me/{self._bot_username}?start={code}"
        return code, deep_link

    def check_linking(self, code: str) -> str | None:
        """Single-use: a matched code is consumed immediately, whether or
        not the caller acts on the result. Returns the verified chat_id, or
        None if the bot hasn't seen `/start <code>` yet (or the code is
        unknown/expired)."""
        expires_at = self._pending_codes.get(code)
        if expires_at is None:
            return None
        if time.monotonic() > expires_at:
            del self._pending_codes[code]
            return None
        for update in self._client.get_updates():
            message = update.get("message") or {}
            text = (message.get("text") or "").strip()
            if text == f"/start {code}":
                del self._pending_codes[code]
                chat = message.get("chat") or {}
                chat_id = chat.get("id")
                return str(chat_id) if chat_id is not None else None
        return None

    def send_test_message(self, chat_id: str) -> None:
        self._client.send_message(
            chat_id, "Cairn is connected. You'll hear from this bot about your job search."
        )


class TelegramNotificationAdapter(NotificationAdapter):
    """Plugs into `NotificationService` exactly like `ConsoleNotificationAdapter`
    -- the outbox doesn't know or care which adapter it's holding. Only a
    short, generic summary goes out: never a full resume, an answer-vault
    value, an API key, or any more candidate detail than the notification
    category itself already implies."""

    def __init__(self, client: TelegramClient, chat_id: str) -> None:
        self._client = client
        self._chat_id = chat_id

    def send(self, entry: NotificationOutboxEntry) -> None:
        self._client.send_message(self._chat_id, _summarize(entry))


def _summarize(entry: NotificationOutboxEntry) -> str:
    title = entry.payload.get("title") if isinstance(entry.payload, dict) else None
    label = _KIND_LABELS.get(entry.kind, entry.kind.replace("_", " "))
    return f"Cairn: {label}" + (f" — {title}" if title else "")


_KIND_LABELS = {
    "strong_match": "a strong job match was found",
    "manual_review": "a job needs your manual review",
    "new_opportunity": "a new opportunity was discovered",
    "daily_digest": "your daily opportunity digest is ready",
    "application_reminder": "you have an application reminder",
    "resume_review_reminder": "a tailored resume is ready for your review",
    "discovery_run_had_failures": "a background service needs attention",
}

# Settings-facing category -> the outbox `kind` string(s) it governs. Most
# categories don't have a real producer wired up yet (see
# docs/engineering/ui_execution.md, Stage 5) -- "background_failure" is the
# one that does, via `DiscoveryScheduler`'s existing
# "discovery_run_had_failures" kind.
CATEGORY_KINDS: dict[str, set[str]] = {
    "strong_match": {"strong_match"},
    "manual_review": {"manual_review"},
    "new_opportunity": {"new_opportunity"},
    "daily_digest": {"daily_digest"},
    "application_reminder": {"application_reminder"},
    "resume_review_reminder": {"resume_review_reminder"},
    "background_failure": {"discovery_run_had_failures"},
}
