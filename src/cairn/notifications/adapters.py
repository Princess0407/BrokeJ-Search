from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Protocol

from cairn.database.models import NotificationOutboxEntry

logger = logging.getLogger(__name__)


class NotificationAdapter(Protocol):
    def send(self, entry: NotificationOutboxEntry) -> None:
        """Raise on delivery failure. Must not raise on success."""
        ...


class ConsoleNotificationAdapter:
    """Default, always-available adapter: logs the notification locally.
    No external service, no mandatory credentials — this is what "notified"
    means out of the box. Telegram or another adapter can be layered in by
    the caller; neither this module nor the daemon requires one."""

    def send(self, entry: NotificationOutboxEntry) -> None:
        logger.info("notification[%s]: %s %s", entry.kind, entry.dedup_key, entry.payload)


class CategoryFilteredAdapter:
    """Wraps another adapter and skips delivery for a kind whose category is
    disabled in the workspace's notification preferences. A skip counts as a
    successful send (not a failure/retry) -- the outbox's job is "deliver if
    wanted," not "keep retrying something the user turned off."""

    def __init__(self, inner: NotificationAdapter, is_kind_enabled: Callable[[str], bool]) -> None:
        self._inner = inner
        self._is_kind_enabled = is_kind_enabled

    def send(self, entry: NotificationOutboxEntry) -> None:
        if not self._is_kind_enabled(entry.kind):
            logger.info("notification[%s]: skipped -- category disabled", entry.kind)
            return
        self._inner.send(entry)
