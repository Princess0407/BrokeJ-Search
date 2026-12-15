"""P8: crash recovery and health reporting for the discovery daemon.

Simulates a process that died mid-run by inserting "running" rows directly
(no real discovery run executes) — the scenario `recover_interrupted_runs`
exists to clean up on the next daemon startup."""

from __future__ import annotations

from datetime import timedelta

from cairn.database.models import DiscoveryRun, SourceLease, SourceRun, utcnow
from cairn.discovery.schemas import SourceCreate
from cairn.runtime import Runtime


def _add_source(runtime: Runtime, name: str = "source") -> str:
    return runtime.discovery.add_source(
        SourceCreate(
            name=name, connector_type="greenhouse", board_identifier=name, company_name="Example"
        )
    )


def _insert_stuck_run(runtime: Runtime, source_id: str, started_at) -> tuple[str, str]:
    with runtime.factory.begin() as session:
        run = DiscoveryRun(trigger="scheduled", status="running", started_at=started_at)
        session.add(run)
        session.flush()
        source_run = SourceRun(
            discovery_run_id=run.id, source_id=source_id, status="running", started_at=started_at
        )
        session.add(source_run)
        session.add(
            SourceLease(
                source_id=source_id,
                owner_token="dead-worker",
                expires_at=started_at + timedelta(minutes=10),
            )
        )
        session.flush()
        return run.id, source_run.id


def test_recover_marks_stale_running_rows_interrupted_and_drops_lease(runtime: Runtime) -> None:
    source_id = _add_source(runtime)
    old = utcnow() - timedelta(minutes=30)
    run_id, source_run_id = _insert_stuck_run(runtime, source_id, old)

    result = runtime.discovery.recover_interrupted_runs(stale_after_minutes=15)
    assert result == {"discovery_runs": 1, "source_runs": 1}

    with runtime.factory() as session:
        run = session.get(DiscoveryRun, run_id)
        source_run = session.get(SourceRun, source_run_id)
        lease = session.get(SourceLease, source_id)
    assert run.status == "interrupted"
    assert run.completed_at is not None
    assert source_run.status == "interrupted"
    assert source_run.error_code == "interrupted_by_restart"
    assert lease is None  # dropped so the source is immediately retryable


def test_recover_does_not_touch_recent_running_rows(runtime: Runtime) -> None:
    """A run that started seconds ago is very plausibly still in flight — the
    staleness threshold must not treat recent activity as a crash."""
    source_id = _add_source(runtime)
    recent = utcnow() - timedelta(seconds=5)
    run_id, source_run_id = _insert_stuck_run(runtime, source_id, recent)

    result = runtime.discovery.recover_interrupted_runs(stale_after_minutes=15)
    assert result == {"discovery_runs": 0, "source_runs": 0}

    with runtime.factory() as session:
        run = session.get(DiscoveryRun, run_id)
        source_run = session.get(SourceRun, source_run_id)
    assert run.status == "running"
    assert source_run.status == "running"


def test_health_report_reflects_pending_retries_and_leases(runtime: Runtime) -> None:
    source_id = _add_source(runtime)
    old = utcnow() - timedelta(minutes=30)
    _insert_stuck_run(runtime, source_id, old)

    report = runtime.discovery.health_report()
    assert report["currently_running"] is True
    assert report["possibly_stuck_runs"] == 1
    assert report["active_leases"] == 1

    runtime.discovery.recover_interrupted_runs(stale_after_minutes=15)
    report = runtime.discovery.health_report()
    assert report["currently_running"] is False
    assert report["possibly_stuck_runs"] == 0
    assert report["active_leases"] == 0


def test_health_report_with_no_activity(runtime: Runtime) -> None:
    report = runtime.discovery.health_report()
    assert report["last_run"] is None
    assert report["currently_running"] is False
    assert report["pending_retries"] == 0
    assert report["active_leases"] == 0
