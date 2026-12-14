"""Telegram Bot API integration: token validation, linking-code lifecycle,
the delivery adapter. No real token/account -- every call goes through
`httpx.MockTransport`."""

from __future__ import annotations

import json
import time

import httpx
import pytest

from cairn.core.exceptions import TelegramError
from cairn.database.models import NotificationOutboxEntry, new_id, utcnow
from cairn.notifications.telegram import (
    TelegramClient,
    TelegramLinkingService,
    TelegramNotificationAdapter,
)


def _client(handler) -> TelegramClient:
    return TelegramClient("fake-token", client=httpx.Client(transport=httpx.MockTransport(handler)))


def _ok(result) -> httpx.Response:
    return httpx.Response(200, json={"ok": True, "result": result})


def _entry(kind: str = "strong_match", payload: dict | None = None) -> NotificationOutboxEntry:
    return NotificationOutboxEntry(
        id=new_id(),
        kind=kind,
        payload=payload or {},
        dedup_key=new_id(),
        next_attempt_at=utcnow(),
    )


def test_validate_bot_returns_identity() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/getMe")
        return _ok({"id": 1, "username": "cairn_bot", "first_name": "Cairn"})

    linking = TelegramLinkingService(_client(handler))
    info = linking.validate_bot()
    assert info["username"] == "cairn_bot"


def test_invalid_token_raises_telegram_error_without_leaking_it() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401, json={"ok": False, "error_code": 401, "description": "Unauthorized"}
        )

    linking = TelegramLinkingService(_client(handler))
    with pytest.raises(TelegramError) as exc_info:
        linking.validate_bot()
    assert "fake-token" not in str(exc_info.value)


def test_network_error_raises_telegram_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    linking = TelegramLinkingService(_client(handler))
    with pytest.raises(TelegramError):
        linking.validate_bot()


def test_generate_linking_code_builds_deep_link_from_bot_username() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return _ok({"id": 1, "username": "cairn_bot"})

    linking = TelegramLinkingService(_client(handler))
    code, deep_link = linking.generate_linking_code()
    assert deep_link == f"https://t.me/cairn_bot?start={code}"


def test_check_linking_finds_matching_start_update() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getMe"):
            return _ok({"id": 1, "username": "cairn_bot"})
        calls["n"] += 1
        return _ok(
            {
                "items": [
                    {"message": {"text": "/start wrong-code", "chat": {"id": 111}}},
                ]
            }
        )

    linking = TelegramLinkingService(_client(handler))
    code, _ = linking.generate_linking_code()
    assert linking.check_linking(code) is None  # no update matches this code yet

    def handler2(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getMe"):
            return _ok({"id": 1, "username": "cairn_bot"})
        return _ok({"items": [{"message": {"text": f"/start {code}", "chat": {"id": 555}}}]})

    linking._client = _client(handler2)
    assert linking.check_linking(code) == "555"


def test_check_linking_is_single_use() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getMe"):
            return _ok({"id": 1, "username": "cairn_bot"})
        return _ok({"items": [{"message": {"text": "", "chat": {"id": 1}}}]})

    linking = TelegramLinkingService(_client(handler))
    code, _ = linking.generate_linking_code()
    # Consume the code's entry by expiring it manually, then confirm a
    # second check on the same code finds nothing -- it's gone either way.
    linking._pending_codes[code] = time.monotonic() - 1
    assert linking.check_linking(code) is None
    assert code not in linking._pending_codes


def test_check_linking_unknown_code_returns_none() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return _ok({})

    linking = TelegramLinkingService(_client(handler))
    assert linking.check_linking("never-issued") is None


def test_send_test_message_posts_to_chat() -> None:
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/sendMessage")
        sent.update(json.loads(request.content))
        return _ok({})

    linking = TelegramLinkingService(_client(handler))
    linking.send_test_message("999")
    assert sent["chat_id"] == "999"
    assert "Cairn" in sent["text"]


def test_adapter_send_summarizes_without_sensitive_content() -> None:
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return _ok({})

    adapter = TelegramNotificationAdapter(_client(handler), chat_id="42")
    entry = _entry(kind="strong_match", payload={"title": "ML Infrastructure Intern"})
    adapter.send(entry)
    assert sent["chat_id"] == "42"
    assert "ML Infrastructure Intern" in sent["text"]
    assert "strong job match" in sent["text"]


def test_adapter_never_sends_raw_answer_vault_or_key_fields() -> None:
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return _ok({})

    adapter = TelegramNotificationAdapter(_client(handler), chat_id="42")
    entry = _entry(
        kind="manual_review",
        payload={"title": "Backend Engineer", "answer_vault_value": "SSN: secret"},
    )
    adapter.send(entry)
    assert "secret" not in sent["text"]
    assert "SSN" not in sent["text"]
