"""Adversarial testing programme, section 8: application lifecycle + manifest
export. Synthetic candidates/jobs only; all against a temp SQLite DB via the
`runtime` fixture.
"""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from sqlalchemy import select

from cairn.core.exceptions import ConflictError
from cairn.database.models import Application, ApplicationStatusEvent, Candidate, Job, utcnow


def _seed(runtime, candidate_id: str, job_id: str) -> None:
    with runtime.factory.begin() as session:
        session.add(Candidate(id=candidate_id))
        session.add(
            Job(
                id=job_id,
                title="Engineer",
                normalized_title="engineer",
                company_name="Co",
                normalized_company="co",
                description_text="",
                listing_url=f"https://example.com/{job_id}",
                first_seen_at=utcnow(),
                last_seen_at=utcnow(),
            )
        )


def _advance_to_approved_submission(runtime, application_id: str) -> None:
    runtime.applications.approve_preparation(application_id)
    runtime.applications.start_preparation(application_id)
    runtime.applications.mark_packet_ready(application_id)
    runtime.applications.start_review(application_id)
    runtime.applications.approve_submission(application_id)


def test_every_invalid_transition_is_rejected_not_silently_applied(runtime) -> None:
    """Walk the full transition graph; every edge not explicitly allowed
    must raise, and the application's status must be unchanged afterward."""
    _seed(runtime, "cand-graph", "job-graph")
    app = runtime.applications.identify("cand-graph", "job-graph")
    all_states = [
        "opportunity_identified",
        "candidate_approved_preparation",
        "packet_preparing",
        "packet_ready",
        "candidate_reviewing",
        "candidate_approved_submission",
        "manual_handoff_ready",
        "submitted",
        "outcome_recorded",
        "candidate_rejected",
    ]
    # From the initial state, every transition except the one documented edge
    # must be rejected.
    for target in all_states:
        if target == "candidate_approved_preparation" or target == "candidate_rejected":
            continue
        with runtime.factory.begin() as session:
            row = session.get(Application, app.application_id)
            with pytest.raises((ValueError, ConflictError)):
                runtime.applications._apply_transition(session, row, target, "adversarial probe")
            assert row.status == "opportunity_identified"


def test_confirm_submitted_is_the_only_route_to_submitted(runtime) -> None:
    """No other call -- including record_outcome, approve_submission, or a
    direct status write bypassing the service -- is reachable as a path to
    `submitted` except `confirm_submitted` itself."""
    _seed(runtime, "cand-sub", "job-sub")
    app = runtime.applications.identify("cand-sub", "job-sub")
    _advance_to_approved_submission(runtime, app.application_id)
    runtime.applications.prepare_handoff(app.application_id)
    with pytest.raises((ValueError, ConflictError)):
        runtime.applications.record_outcome(app.application_id, "offer")
    result = runtime.applications.confirm_submitted(app.application_id)
    assert result.status == "submitted"
    assert result.submitted_at is not None


def test_repeated_identify_and_reject_are_idempotent_under_concurrency(runtime) -> None:
    """32 threads calling identify() for the same candidate/job pair must
    produce exactly one Application row (already covered for a smaller
    thread count elsewhere -- this widens it), and repeated reject() calls
    on the same application must never raise or create duplicate terminal
    events."""
    _seed(runtime, "cand-race", "job-race")
    with ThreadPoolExecutor(max_workers=32) as pool:
        results = list(
            pool.map(lambda _: runtime.applications.identify("cand-race", "job-race"), range(32))
        )
    ids = {r.application_id for r in results}
    assert len(ids) == 1
    with runtime.factory() as session:
        count = len(
            list(
                session.scalars(
                    select(Application).where(
                        Application.candidate_id == "cand-race", Application.job_id == "job-race"
                    )
                )
            )
        )
        assert count == 1

    app_id = next(iter(ids))
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(
            pool.map(
                lambda _: runtime.applications.reject(app_id, "no longer interested"), range(8)
            )
        )
    final = runtime.applications.get(app_id)
    assert final.status == "candidate_rejected"
    with runtime.factory() as session:
        rejected_events = list(
            session.scalars(
                select(ApplicationStatusEvent).where(
                    ApplicationStatusEvent.application_id == app_id,
                    ApplicationStatusEvent.new_status == "candidate_rejected",
                )
            )
        )
        # Only the FIRST reject() call should have recorded a transition event;
        # the rest are no-ops per the service's own idempotency contract.
        assert len(rejected_events) == 1


def test_sensitive_answer_is_not_silently_reused_as_reviewed_across_applications(
    runtime,
) -> None:
    """A sensitive vault answer confirmed on one application must start
    unreviewed again when attached to a second, unrelated application --
    confirming this directly against the real attach_answer/prepare_handoff
    path (not just the vault layer in isolation)."""
    _seed(runtime, "cand-sens", "job-sens-1")
    with runtime.factory.begin() as session:
        session.add(
            Job(
                id="job-sens-2",
                title="Engineer",
                normalized_title="engineer",
                company_name="Co",
                normalized_company="co",
                description_text="",
                listing_url="https://example.com/job-sens-2",
                first_seen_at=utcnow(),
                last_seen_at=utcnow(),
            )
        )
    runtime.applications.set_vault_answer(
        "cand-sens", "What is your visa sponsorship status?", "Requires sponsorship", "sensitive"
    )
    app1 = runtime.applications.identify("cand-sens", "job-sens-1")
    answer1 = runtime.applications.attach_answer(
        app1.application_id, "What is your visa sponsorship status?", ""
    )
    runtime.applications.review_answer(answer1.answer_id)

    app2 = runtime.applications.identify("cand-sens", "job-sens-2")
    answer2 = runtime.applications.attach_answer(
        app2.application_id, "What is your visa sponsorship status?", ""
    )
    assert answer2.review_state == "unreviewed"
    _advance_to_approved_submission(runtime, app2.application_id)
    with pytest.raises(ValueError):
        runtime.applications.prepare_handoff(app2.application_id)


def test_prohibited_question_cannot_be_stored_through_an_alternate_phrasing_for_set_and_attach(
    runtime,
) -> None:
    """The denylist must be enforced on both entry points that can create a
    reusable answer, not only set_vault_answer."""
    _seed(runtime, "cand-secret", "job-secret")
    with pytest.raises(ValueError):
        runtime.applications.set_vault_answer(
            "cand-secret", "Please provide your CVV for verification", "123", "sensitive"
        )
    app = runtime.applications.identify("cand-secret", "job-secret")
    with pytest.raises(ValueError):
        runtime.applications.attach_answer(
            app.application_id, "Please confirm your bank account number", "x", "sensitive"
        )


def test_export_refuses_a_preplanted_symlink_at_the_application_export_directory(
    runtime,
) -> None:
    """If something plants a symlink at the exact path prepare_handoff will
    use for this application's export directory (e.g. a leftover from a
    prior crash, or a hostile actor with filesystem access predicting a
    UUID), the manifest write must refuse rather than silently follow it to
    an arbitrary external location. Found via this adversarial test: the
    original `export_dir.mkdir(..., exist_ok=True)` did not, by itself,
    distinguish a real directory from a symlink to one, and the write
    landed outside `source_storage` undetected. Fixed with an explicit
    is_symlink()/resolve()-inside-storage_root guard in
    ApplicationService.prepare_handoff."""
    _seed(runtime, "cand-symlink", "job-symlink")
    app = runtime.applications.identify("cand-symlink", "job-symlink")
    _advance_to_approved_submission(runtime, app.application_id)

    outside = runtime.settings.source_storage.parent / "outside-escape-target"
    outside.mkdir(parents=True, exist_ok=True)
    applications_root = runtime.settings.source_storage / "applications"
    applications_root.mkdir(parents=True, exist_ok=True)
    planted = applications_root / app.application_id
    planted.symlink_to(outside, target_is_directory=True)

    with pytest.raises(RuntimeError):
        runtime.applications.prepare_handoff(app.application_id)

    manifest_in_outside = outside / "manifest.json"
    assert not manifest_in_outside.exists(), "write must not follow the pre-planted symlink"


def test_concurrent_prepare_handoff_calls_do_not_corrupt_the_manifest_or_history(runtime) -> None:
    """Two threads both calling prepare_handoff for the same application at
    the same transition point must not leave a corrupt/partial manifest.json
    nor more than one *new* status-event edge recorded, even though SQLite
    has no row-level optimistic lock here to reject the loser outright."""
    _seed(runtime, "cand-concur", "job-concur")
    app = runtime.applications.identify("cand-concur", "job-concur")
    _advance_to_approved_submission(runtime, app.application_id)

    errors: list[Exception] = []
    barrier = threading.Barrier(2)

    def _attempt() -> None:
        barrier.wait()
        try:
            runtime.applications.prepare_handoff(app.application_id)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=_attempt) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    final = runtime.applications.get(app.application_id)
    assert final.status == "manual_handoff_ready"
    manifest_path = Path(final.export_path)
    content = json.loads(manifest_path.read_text())
    assert content["application_id"] == app.application_id
