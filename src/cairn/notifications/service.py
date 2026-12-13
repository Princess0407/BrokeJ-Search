from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update

from cairn.database import SessionFactory
from cairn.database.models import NotificationOutboxEntry, new_id, utcnow
from cairn.notifications.adapters import ConsoleNotificationAdapter, NotificationAdapter
from cairn.notifications.schemas import NotificationResult

_MAX_ATTEMPTS = 5
_BACKOFF_BASE_SECONDS = 30
_STALE_CLAIM_SECONDS = 300


class NotificationService:
    """Durable outbox dispatch. Never owns or mutates application/discovery
    state (ADR-001 rule 5) — a failed notification never rolls back, retries,
    or otherwise affects the domain operation that enqueued it; enqueuing
    itself cannot fail the caller's transaction since it only ever inserts
    a row, and a duplicate `dedup_key` is a silent idempotent no-op."""

    def __init__(self, factory: SessionFactory, adapter: NotificationAdapter | None = None) -> None:
        self.factory = factory
        self.adapter = adapter or ConsoleNotificationAdapter()

    def enqueue(self, kind: str, payload: dict[str, Any], dedup_key: str) -> NotificationResult:
        with self.factory.begin() as session:
            existing = session.scalar(
                select(NotificationOutboxEntry).where(
                    NotificationOutboxEntry.dedup_key == dedup_key
                )
            )
            if existing:
                return self._to_result(existing)
            row = NotificationOutboxEntry(
                id=new_id(),
                kind=kind,
                payload=payload,
                dedup_key=dedup_key,
                next_attempt_at=utcnow(),
            )
            session.add(row)
            session.flush()
            return self._to_result(row)

    def deliver_pending(self, max_attempts: int = _MAX_ATTEMPTS) -> dict[str, int]:
        """Claim-then-send: each entry is atomically flipped pending->in_progress
        in its own short transaction *before* the side-effecting `adapter.send()`
        runs, so two concurrent callers (e.g. two daemon workers) can never both
        send the same notification — the loser's claim UPDATE affects 0 rows and
        it moves on. A worker that crashes after claiming leaves the entry
        `in_progress`; a later `deliver_pending()` call reclaims it once
        `_STALE_CLAIM_SECONDS` has passed, mirroring discovery's crash-recovery
        heuristic (and the same documented false-positive window: a legitimately
        slow `adapter.send()` could be reclaimed and sent twice — acceptable for
        this local-first tool's single-daemon-process concurrency model)."""
        now = utcnow()
        with self.factory() as session:
            candidate_ids = list(
                session.scalars(
                    select(NotificationOutboxEntry.id)
                    .where(
                        NotificationOutboxEntry.status == "pending",
                        NotificationOutboxEntry.next_attempt_at <= now,
                    )
                    .union(
                        select(NotificationOutboxEntry.id).where(
                            NotificationOutboxEntry.status == "in_progress",
                            NotificationOutboxEntry.claimed_at
                            < now - timedelta(seconds=_STALE_CLAIM_SECONDS),
                        )
                    )
                    .order_by(NotificationOutboxEntry.id)
                )
            )

        delivered = 0
        failed = 0
        deferred = 0
        for entry_id in candidate_ids:
            entry = self._claim(entry_id, now)
            if entry is None:
                continue  # another worker already claimed or finished it
            try:
                self.adapter.send(entry)
            except Exception as exc:  # noqa: BLE001 — any adapter failure is a retry signal
                outcome = self._record_failure(entry_id, exc, max_attempts, now)
                if outcome == "failed":
                    failed += 1
                else:
                    deferred += 1
            else:
                self._record_success(entry_id, now)
                delivered += 1
        return {"delivered": delivered, "failed": failed, "deferred": deferred}

    def _claim(self, entry_id: str, now: datetime) -> NotificationOutboxEntry | None:
        stale_cutoff = now - timedelta(seconds=_STALE_CLAIM_SECONDS)
        with self.factory.begin() as session:
            result = session.execute(
                update(NotificationOutboxEntry)
                .where(
                    NotificationOutboxEntry.id == entry_id,
                    (NotificationOutboxEntry.status == "pending")
                    | (
                        (NotificationOutboxEntry.status == "in_progress")
                        & (NotificationOutboxEntry.claimed_at < stale_cutoff)
                    ),
                )
                .values(status="in_progress", claimed_at=now)
            )
            if result.rowcount == 0:
                return None
            entry = session.get(NotificationOutboxEntry, entry_id)
            assert entry is not None
            session.expunge(entry)
            return entry

    def _record_success(self, entry_id: str, now: datetime) -> None:
        with self.factory.begin() as session:
            session.execute(
                update(NotificationOutboxEntry)
                .where(NotificationOutboxEntry.id == entry_id)
                .values(status="delivered", delivered_at=now)
            )

    def _record_failure(
        self, entry_id: str, exc: Exception, max_attempts: int, now: datetime
    ) -> str:
        with self.factory.begin() as session:
            entry = session.get(NotificationOutboxEntry, entry_id)
            assert entry is not None
            entry.attempts += 1
            entry.last_error = f"{type(exc).__name__}: {exc}"
            if entry.attempts >= max_attempts:
                entry.status = "failed"
                return "failed"
            entry.status = "pending"
            entry.next_attempt_at = now + timedelta(
                seconds=_BACKOFF_BASE_SECONDS * (2 ** (entry.attempts - 1))
            )
            return "deferred"

    def list_pending(self) -> list[NotificationResult]:
        with self.factory() as session:
            rows = list(
                session.scalars(
                    select(NotificationOutboxEntry).where(
                        NotificationOutboxEntry.status.in_(("pending", "in_progress"))
                    )
                )
            )
            return [self._to_result(r) for r in rows]

    @staticmethod
    def _to_result(row: NotificationOutboxEntry) -> NotificationResult:
        return NotificationResult(
            notification_id=row.id,
            kind=row.kind,
            payload=row.payload,
            dedup_key=row.dedup_key,
            status=row.status,
            attempts=row.attempts,
            next_attempt_at=row.next_attempt_at,
            last_error=row.last_error,
            created_at=row.created_at,
            delivered_at=row.delivered_at,
        )
