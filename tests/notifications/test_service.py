"""NotificationService: durable outbox, dedup, retry/backoff, never mutates
domain state. Full unit coverage with a controllable fake adapter."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta
from threading import Lock

from sqlalchemy import select

from cairn.database.models import NotificationOutboxEntry, utcnow
from cairn.notifications.service import NotificationService
from cairn.runtime import Runtime


class _FailingAdapter:
    def __init__(self, fail_times: int = 0) -> None:
        self.fail_times = fail_times
        self.sent: list[NotificationOutboxEntry] = []

    def send(self, entry: NotificationOutboxEntry) -> None:
        if self.fail_times > 0:
            self.fail_times -= 1
            raise RuntimeError("simulated delivery failure")
        self.sent.append(entry)


def test_enqueue_is_idempotent_by_dedup_key(runtime: Runtime) -> None:
    service = NotificationService(runtime.factory)
    first = service.enqueue("job_alert", {"job_id": "j1"}, dedup_key="alert:j1")
    second = service.enqueue("job_alert", {"job_id": "j1"}, dedup_key="alert:j1")
    assert first.notification_id == second.notification_id

    with runtime.factory() as session:
        rows = list(session.scalars(select(NotificationOutboxEntry)))
    assert len(rows) == 1


def test_deliver_pending_marks_delivered_on_success(runtime: Runtime) -> None:
    adapter = _FailingAdapter(fail_times=0)
    service = NotificationService(runtime.factory, adapter=adapter)
    service.enqueue("job_alert", {"job_id": "j1"}, dedup_key="alert:j1")
    result = service.deliver_pending()
    assert result == {"delivered": 1, "failed": 0, "deferred": 0}
    assert service.list_pending() == []
    assert len(adapter.sent) == 1


def test_delivery_failure_retries_with_backoff_then_fails_after_max_attempts(
    runtime: Runtime,
) -> None:
    adapter = _FailingAdapter(fail_times=10)
    service = NotificationService(runtime.factory, adapter=adapter)
    service.enqueue("job_alert", {"job_id": "j1"}, dedup_key="alert:j1")

    # First attempt fails and defers — but with a backoff delay, so the next
    # immediate deliver_pending() call does not retry it (not due yet).
    result = service.deliver_pending(max_attempts=3)
    assert result == {"delivered": 0, "failed": 0, "deferred": 1}
    result = service.deliver_pending(max_attempts=3)
    assert result == {"delivered": 0, "failed": 0, "deferred": 0}  # not due yet

    with runtime.factory.begin() as session:
        row = session.scalar(select(NotificationOutboxEntry))
        row.next_attempt_at = row.created_at  # force it due now, for the test

    result = service.deliver_pending(max_attempts=3)
    assert result["deferred"] == 1
    with runtime.factory.begin() as session:
        row = session.scalar(select(NotificationOutboxEntry))
        row.next_attempt_at = row.created_at

    result = service.deliver_pending(max_attempts=3)
    assert result["failed"] == 1  # exhausted max_attempts=3

    with runtime.factory() as session:
        row = session.scalar(select(NotificationOutboxEntry))
    assert row.status == "failed"
    assert row.attempts == 3
    assert "RuntimeError" in row.last_error


def test_failed_delivery_does_not_raise_or_affect_other_rows(runtime: Runtime) -> None:
    adapter = _FailingAdapter(fail_times=0)
    service = NotificationService(runtime.factory, adapter=adapter)
    service.enqueue("a", {}, dedup_key="a")
    service.enqueue("b", {}, dedup_key="b")
    adapter.fail_times = 1  # only the first delivered in this batch fails
    result = service.deliver_pending()
    assert result["delivered"] == 1
    assert result["deferred"] == 1


def test_concurrent_deliver_pending_sends_each_entry_at_most_once(runtime: Runtime) -> None:
    """Regression test for a real race found via scripts/stress_concurrency.py:
    two workers both running deliver_pending() at once must never both call
    adapter.send() for the same entry — the atomic pending->in_progress claim
    in _claim() must make the second worker's claim UPDATE affect 0 rows."""
    send_counts: dict[str, int] = {}
    lock = Lock()

    class _CountingAdapter:
        def send(self, entry: NotificationOutboxEntry) -> None:
            with lock:
                send_counts[entry.id] = send_counts.get(entry.id, 0) + 1

    service = NotificationService(runtime.factory, adapter=_CountingAdapter())
    for i in range(20):
        service.enqueue("stress", {"i": i}, dedup_key=f"stress-{i}")

    with ThreadPoolExecutor(max_workers=16) as pool:
        futures = [pool.submit(service.deliver_pending) for _ in range(16)]
        for future in as_completed(futures):
            future.result()

    assert len(send_counts) == 20
    assert all(count == 1 for count in send_counts.values()), send_counts


def test_stale_in_progress_claim_is_reclaimed_after_crash(runtime: Runtime) -> None:
    """A worker that claimed an entry (status=in_progress) and then crashed
    before recording an outcome must not strand the notification forever."""
    adapter = _FailingAdapter(fail_times=0)
    service = NotificationService(runtime.factory, adapter=adapter)
    entry = service.enqueue("job_alert", {"job_id": "j1"}, dedup_key="alert:j1")

    with runtime.factory.begin() as session:
        row = session.get(NotificationOutboxEntry, entry.notification_id)
        row.status = "in_progress"
        row.claimed_at = utcnow() - timedelta(seconds=600)  # far past the staleness window

    result = service.deliver_pending()
    assert result == {"delivered": 1, "failed": 0, "deferred": 0}
    assert len(adapter.sent) == 1
