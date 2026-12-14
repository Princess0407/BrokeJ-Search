"""Adversarial testing programme, section 9: honest notification delivery
semantics. Proves, rather than asserts, that Cairn's outbox provides
at-least-once delivery to the external adapter (never exactly-once), and
documents exactly where the uncertain-delivery window is.
"""

from __future__ import annotations

from datetime import timedelta

from cairn.database.models import NotificationOutboxEntry, utcnow
from cairn.notifications.service import NotificationService


class _CountingAdapter:
    def __init__(self) -> None:
        self.send_count = 0

    def send(self, entry: NotificationOutboxEntry) -> None:
        self.send_count += 1


def test_delivery_is_at_least_once_not_exactly_once_across_a_crash_after_send(runtime) -> None:
    """The only atomicity guarantee the outbox provides is around the
    *claim* (pending -> in_progress), not around the external side effect
    itself. If a worker's `adapter.send()` call genuinely succeeds and the
    process then dies before `_record_success()` commits, the entry is
    still `in_progress` and will legitimately be reclaimed and re-sent once
    the staleness window elapses -- this is a real, structural at-least-once
    guarantee, not an at-most-once or exactly-once one. This test proves it
    by directly simulating that exact crash point: claim succeeds, send()
    is called and succeeds, but the outcome is never recorded (the
    "crash"), then a second deliver_pending() call (after backdating
    claimed_at past the staleness window) must call send() again."""
    adapter = _CountingAdapter()
    service = NotificationService(runtime.factory, adapter=adapter)
    entry = service.enqueue("crash-test", {}, dedup_key="crash-after-send")

    claimed = service._claim(entry.notification_id, utcnow())
    assert claimed is not None
    adapter.send(claimed)  # the external action "succeeds"...
    assert adapter.send_count == 1
    # ...but the process "crashes" right here, before _record_success() runs.
    # Simulate the staleness window elapsing so a later caller may reclaim it.
    with runtime.factory.begin() as session:
        row = session.get(NotificationOutboxEntry, entry.notification_id)
        row.claimed_at = utcnow() - timedelta(seconds=301)

    result = service.deliver_pending()
    assert result["delivered"] == 1
    assert adapter.send_count == 2, (
        "this is the documented, accepted tradeoff: at-least-once delivery, "
        "not exactly-once -- a legitimately successful send can be repeated "
        "if the process dies before recording the outcome"
    )
