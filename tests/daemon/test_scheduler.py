"""DiscoveryScheduler: recovery runs before scheduling, and a run with
failures enqueues exactly one notification without ever touching domain
state directly (it only calls through the services it is given)."""

from __future__ import annotations

import asyncio

from cairn.daemon.scheduler import DiscoveryScheduler
from cairn.discovery.schemas import DiscoverySummary


class _FakeDiscoveryService:
    def __init__(self, summary: DiscoverySummary) -> None:
        self.summary = summary
        self.recover_calls = 0
        self.run_calls = 0
        self.retry_calls = 0

    def recover_interrupted_runs(self, stale_after_minutes: int = 15) -> dict[str, int]:
        self.recover_calls += 1
        return {"discovery_runs": 0, "source_runs": 0}

    async def run_due_retries(self) -> None:
        self.retry_calls += 1

    async def run(self, trigger: str = "scheduled") -> DiscoverySummary:
        self.run_calls += 1
        return self.summary


class _FakeNotificationService:
    def __init__(self) -> None:
        self.enqueued: list[tuple[str, dict, str]] = []
        self.delivered = 0

    def enqueue(self, kind: str, payload: dict, dedup_key: str) -> None:
        self.enqueued.append((kind, payload, dedup_key))

    def deliver_pending(self) -> dict[str, int]:
        self.delivered += 1
        return {"delivered": 0, "failed": 0, "deferred": 0}


def _summary(failed: int, succeeded: int) -> DiscoverySummary:
    return DiscoverySummary(
        run_id="run-1",
        status="partial" if failed else "succeeded",
        sources_succeeded=succeeded,
        sources_failed=failed,
        fetched=0,
        created=0,
        updated=0,
    )


def test_recover_calls_service_recovery() -> None:
    service = _FakeDiscoveryService(_summary(0, 1))
    scheduler = DiscoveryScheduler(service, interval_minutes=60)
    scheduler.recover()
    assert service.recover_calls == 1


def test_run_with_failures_enqueues_one_notification() -> None:
    service = _FakeDiscoveryService(_summary(failed=2, succeeded=1))
    notifications = _FakeNotificationService()
    scheduler = DiscoveryScheduler(service, interval_minutes=60, notifications=notifications)
    asyncio.run(scheduler._run_async())
    assert len(notifications.enqueued) == 1
    kind, payload, dedup_key = notifications.enqueued[0]
    assert kind == "discovery_run_had_failures"
    assert payload == {"failed_sources": 2, "succeeded_sources": 1}
    assert dedup_key == "discovery_run_failures:run-1"
    assert notifications.delivered == 1


def test_run_without_failures_enqueues_nothing() -> None:
    service = _FakeDiscoveryService(_summary(failed=0, succeeded=3))
    notifications = _FakeNotificationService()
    scheduler = DiscoveryScheduler(service, interval_minutes=60, notifications=notifications)
    asyncio.run(scheduler._run_async())
    assert notifications.enqueued == []


def test_run_without_notification_service_configured_does_not_error() -> None:
    service = _FakeDiscoveryService(_summary(failed=1, succeeded=0))
    scheduler = DiscoveryScheduler(service, interval_minutes=60)
    asyncio.run(scheduler._run_async())  # must not raise even with notifications=None
