from __future__ import annotations

import asyncio
import logging
import signal
from types import FrameType

from apscheduler.schedulers.blocking import BlockingScheduler

from cairn.discovery.service import DiscoveryService
from cairn.notifications.service import NotificationService

logger = logging.getLogger(__name__)


class DiscoveryScheduler:
    """APScheduler owns only the schedule trigger (ADR-001: "daemon owns the
    APScheduler adapter ... discovery does not import APScheduler"). All
    durable state — run history, leases, retries — lives in `discovery`'s own
    tables; this class never becomes the source of truth for anything."""

    def __init__(
        self,
        service: DiscoveryService,
        interval_minutes: int,
        timezone: str = "UTC",
        notifications: NotificationService | None = None,
    ) -> None:
        self.service = service
        self.interval_minutes = interval_minutes
        self.scheduler = BlockingScheduler(timezone=timezone)
        self.notifications = notifications

    def _run(self) -> None:
        try:
            asyncio.run(self._run_async())
        except Exception:
            logger.exception("Scheduled discovery run failed")

    async def _run_async(self) -> None:
        await self.service.run_due_retries()
        summary = await self.service.run(trigger="scheduled")
        if self.notifications and summary.sources_failed:
            self.notifications.enqueue(
                kind="discovery_run_had_failures",
                payload={
                    "failed_sources": summary.sources_failed,
                    "succeeded_sources": summary.sources_succeeded,
                },
                dedup_key=f"discovery_run_failures:{summary.run_id}",
            )
        if self.notifications:
            self.notifications.deliver_pending()

    def recover(self) -> dict[str, int]:
        """Crash recovery, run once on startup before any scheduled job fires.
        See DiscoveryService.recover_interrupted_runs for the exact heuristic
        and its documented false-positive window."""
        result = self.service.recover_interrupted_runs()
        if result["source_runs"]:
            logger.warning(
                "Recovered %d interrupted source run(s) from a previous crash",
                result["source_runs"],
            )
        return result

    def start(self) -> None:
        self.recover()
        self.scheduler.add_job(
            self._run,
            "interval",
            minutes=self.interval_minutes,
            id="daily-discovery",
            max_instances=1,
            coalesce=True,
        )

        def _graceful_shutdown(signum: int, _frame: FrameType | None) -> None:
            logger.info("Received signal %s, shutting down scheduler gracefully", signum)
            self.scheduler.shutdown(wait=False)

        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                signal.signal(sig, _graceful_shutdown)
            except ValueError:
                # Not the main thread, or platform doesn't support this signal
                # (e.g. under some test runners) — best-effort only.
                pass

        self._run()
        self.scheduler.start()
