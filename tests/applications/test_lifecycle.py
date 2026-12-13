"""Application packet lifecycle: approvals, idempotency, and submission gating."""

from __future__ import annotations

import json
import stat

import pytest

from cairn.core.exceptions import ConflictError, NotFoundError
from cairn.runtime import Runtime

from .helpers import seed_candidate_only, seed_job


def test_identify_is_idempotent(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    job_id = seed_job(runtime)

    first = runtime.applications.identify("candidate", job_id)
    second = runtime.applications.identify("candidate", job_id)

    assert first.application_id == second.application_id
    assert first.status == "opportunity_identified"


def test_full_happy_path_requires_explicit_confirm_submitted(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)

    app = runtime.applications.approve_preparation(app.application_id)
    assert app.status == "candidate_approved_preparation"

    app = runtime.applications.start_preparation(
        app.application_id, cover_letter_text="Dear hiring manager,"
    )
    assert app.status == "packet_preparing"
    assert app.cover_letter_text == "Dear hiring manager,"

    app = runtime.applications.mark_packet_ready(app.application_id)
    assert app.status == "packet_ready"

    app = runtime.applications.start_review(app.application_id)
    assert app.status == "candidate_reviewing"

    app = runtime.applications.approve_submission(app.application_id)
    assert app.status == "candidate_approved_submission"
    assert app.submitted_at is None

    app = runtime.applications.prepare_handoff(app.application_id)
    assert app.status == "manual_handoff_ready"
    assert app.export_path is not None
    assert app.submitted_at is None  # handoff readiness is NOT submission

    manifest = json.loads(open(app.export_path).read())
    assert manifest["application_id"] == app.application_id
    assert "manual_handoff_instructions" in manifest

    # Only confirm_submitted can set submitted_at / status=submitted.
    app = runtime.applications.confirm_submitted(app.application_id)
    assert app.status == "submitted"
    assert app.submitted_at is not None

    app = runtime.applications.record_outcome(app.application_id, "offer")
    assert app.status == "outcome_recorded"
    assert app.outcome == "offer"

    # History records every transition, in order, from None.
    assert app.history[0].old_status is None
    assert app.history[0].new_status == "opportunity_identified"
    assert [e.new_status for e in app.history][-1] == "outcome_recorded"


def test_manifest_file_has_restrictive_permissions(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)
    app = runtime.applications.approve_preparation(app.application_id)
    app = runtime.applications.start_preparation(app.application_id)
    app = runtime.applications.mark_packet_ready(app.application_id)
    app = runtime.applications.start_review(app.application_id)
    app = runtime.applications.approve_submission(app.application_id)
    app = runtime.applications.prepare_handoff(app.application_id)

    mode = stat.S_IMODE(__import__("os").stat(app.export_path).st_mode)
    assert mode == 0o600


def test_invalid_transition_is_rejected(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)

    with pytest.raises(ValueError):
        # Cannot jump straight to submitted.
        runtime.applications.confirm_submitted(app.application_id)


def test_repeated_approve_preparation_is_a_clear_conflict(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)
    app = runtime.applications.approve_preparation(app.application_id)

    with pytest.raises(ConflictError):
        runtime.applications.approve_preparation(app.application_id)


def test_reject_is_idempotent(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)

    first = runtime.applications.reject(app.application_id, "no longer interested")
    second = runtime.applications.reject(app.application_id)

    assert first.status == second.status == "candidate_rejected"
    assert first.rejection_reason == "no longer interested"


def test_cannot_reject_an_application_with_recorded_outcome(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)
    app = runtime.applications.approve_preparation(app.application_id)
    app = runtime.applications.start_preparation(app.application_id)
    app = runtime.applications.mark_packet_ready(app.application_id)
    app = runtime.applications.start_review(app.application_id)
    app = runtime.applications.approve_submission(app.application_id)
    app = runtime.applications.prepare_handoff(app.application_id)
    app = runtime.applications.confirm_submitted(app.application_id)
    app = runtime.applications.record_outcome(app.application_id, "rejected_by_employer")

    with pytest.raises(ConflictError):
        runtime.applications.reject(app.application_id)


def test_mark_packet_ready_blocked_by_unapproved_resume(runtime: Runtime) -> None:
    """A resume still pending_review must not let a packet reach packet_ready."""
    from cairn.database.models import ProfileVersion, TailoredResume

    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)
    app = runtime.applications.approve_preparation(app.application_id)

    with runtime.factory.begin() as session:
        pv = ProfileVersion(candidate_id="candidate", version_number=1, semantic_hash="x" * 64)
        session.add(pv)
        session.flush()
        resume = TailoredResume(
            candidate_id="candidate",
            job_id=job_id,
            profile_version_id=pv.id,
            engine_version="test-v1",
            content_snapshot={},
            approval_status="pending_review",
        )
        session.add(resume)
        session.flush()
        resume_id = resume.id

    app = runtime.applications.start_preparation(app.application_id, tailored_resume_id=resume_id)
    assert app.tailored_resume_id == resume_id

    with pytest.raises(ValueError):
        runtime.applications.mark_packet_ready(app.application_id)

    with runtime.factory.begin() as session:
        session.get(TailoredResume, resume_id).approval_status = "approved"

    app = runtime.applications.mark_packet_ready(app.application_id)
    assert app.status == "packet_ready"


def test_prepare_handoff_blocked_by_unreviewed_sensitive_answer(runtime: Runtime) -> None:
    """The exported packet must never carry an unreviewed sensitive/personal answer."""
    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)
    app = runtime.applications.approve_preparation(app.application_id)
    app = runtime.applications.start_preparation(app.application_id)
    runtime.applications.attach_answer(
        app.application_id, "Do you require sponsorship?", "No", "sensitive"
    )
    app = runtime.applications.mark_packet_ready(app.application_id)
    app = runtime.applications.start_review(app.application_id)
    app = runtime.applications.approve_submission(app.application_id)

    with pytest.raises(ValueError):
        runtime.applications.prepare_handoff(app.application_id)

    # Still blocked until the answer is explicitly reviewed.
    answers = runtime.applications.list_answers(app.application_id)
    runtime.applications.review_answer(answers[0].answer_id)

    app = runtime.applications.prepare_handoff(app.application_id)
    assert app.status == "manual_handoff_ready"


def test_prepare_handoff_writes_no_leftover_temp_file(runtime: Runtime) -> None:
    import os

    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)
    app = runtime.applications.approve_preparation(app.application_id)
    app = runtime.applications.start_preparation(app.application_id)
    app = runtime.applications.mark_packet_ready(app.application_id)
    app = runtime.applications.start_review(app.application_id)
    app = runtime.applications.approve_submission(app.application_id)
    app = runtime.applications.prepare_handoff(app.application_id)

    export_dir = os.path.dirname(app.export_path)
    assert os.listdir(export_dir) == ["manifest.json"]


def test_get_missing_application_raises_not_found(runtime: Runtime) -> None:
    with pytest.raises(NotFoundError):
        runtime.applications.get("does-not-exist")


def test_listing_lifecycle_is_independent_of_application_lifecycle(runtime: Runtime) -> None:
    """Rejecting an application must not change the job's listing status."""
    from cairn.database.models import Job

    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)
    runtime.applications.reject(app.application_id)

    with runtime.factory() as session:
        job = session.get(Job, job_id)
        assert job.status == "discovered"
