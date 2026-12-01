"""Integration tests for P3 provenance snapshots and derivation records."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import select

from cairn.database.models import (
    DerivationInput,
    DerivationRecord,
    Job,
    JobDescriptionSnapshot,
    QualificationAssessment,
    RequirementSourceSnapshot,
)
from cairn.runtime import Runtime


def _make_job(
    session,
    description_text: str = "We need Python developers with 3+ years experience.",
) -> Job:
    job = Job(
        title="Software Engineer",
        normalized_title="software engineer",
        company_name="Acme Corp",
        normalized_company="acme corp",
        description_text=description_text,
        listing_url="https://example.com/job/1",
        required_skills=["Python"],
        preferred_skills=[],
        locations=["Remote"],
        work_arrangement="remote",
    )
    session.add(job)
    session.flush()
    return job


# ---------------------------------------------------------------------------
# JobDescriptionSnapshot
# ---------------------------------------------------------------------------


def test_description_snapshot_created_on_decompose(runtime: Runtime) -> None:
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.decompose_job(job_id)

    with runtime.factory.begin() as session:
        snaps = list(
            session.scalars(
                select(JobDescriptionSnapshot).where(JobDescriptionSnapshot.job_id == job_id)
            )
        )
    assert len(snaps) == 1
    snap = snaps[0]
    assert snap.normalized_text == "We need Python developers with 3+ years experience."
    assert len(snap.content_hash) == 64
    assert snap.normalization_version == "html_to_text-v1"


def test_description_snapshot_idempotent(runtime: Runtime) -> None:
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.decompose_job(job_id)
    runtime.evaluation.decompose_job(job_id)

    with runtime.factory.begin() as session:
        count = len(
            list(
                session.scalars(
                    select(JobDescriptionSnapshot).where(JobDescriptionSnapshot.job_id == job_id)
                )
            )
        )
    assert count == 1


def test_description_snapshot_new_on_description_change(runtime: Runtime) -> None:
    with runtime.factory.begin() as session:
        job = _make_job(session, "Original description.")
        job_id = job.id

    runtime.evaluation.decompose_job(job_id)

    with runtime.factory.begin() as session:
        job = session.get(Job, job_id)
        job.description_text = "Updated description with more requirements."

    runtime.evaluation.decompose_job(job_id)

    with runtime.factory.begin() as session:
        snaps = list(
            session.scalars(
                select(JobDescriptionSnapshot).where(JobDescriptionSnapshot.job_id == job_id)
            )
        )
    assert len(snaps) == 2
    assert len({s.content_hash for s in snaps}) == 2


def test_description_snapshot_immutability(runtime: Runtime) -> None:
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.decompose_job(job_id)

    with runtime.factory.begin() as session:
        snap = session.scalar(
            select(JobDescriptionSnapshot).where(JobDescriptionSnapshot.job_id == job_id)
        )
        original_hash = snap.content_hash
        snap_id = snap.id

    runtime.evaluation.decompose_job(job_id)

    with runtime.factory.begin() as session:
        snap = session.get(JobDescriptionSnapshot, snap_id)
        assert snap.content_hash == original_hash


# ---------------------------------------------------------------------------
# RequirementSourceSnapshot
# ---------------------------------------------------------------------------


def test_requirement_source_snapshot_created(runtime: Runtime) -> None:
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.decompose_job(job_id)

    with runtime.factory.begin() as session:
        snaps = list(
            session.scalars(
                select(RequirementSourceSnapshot).where(RequirementSourceSnapshot.job_id == job_id)
            )
        )
    assert len(snaps) == 1
    snap = snaps[0]
    assert len(snap.source_hash) == 64
    assert snap.serialization_version == "RequirementSource-v1"
    assert snap.job_description_snapshot_id is not None


def test_requirement_source_snapshot_links_description_snapshot(runtime: Runtime) -> None:
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.decompose_job(job_id)

    with runtime.factory.begin() as session:
        rss = session.scalar(
            select(RequirementSourceSnapshot).where(RequirementSourceSnapshot.job_id == job_id)
        )
        jds = session.get(JobDescriptionSnapshot, rss.job_description_snapshot_id)
    assert jds is not None
    assert jds.job_id == job_id


def test_requirement_source_snapshot_hash_matches_assessment_hash(
    runtime: Runtime, resume_path: Path
) -> None:
    candidate_id = "cand-snap-hash"
    runtime.profiles.ingest_resume(candidate_id, resume_path)

    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        assessment = session.scalar(
            select(QualificationAssessment).where(
                QualificationAssessment.candidate_id == candidate_id,
                QualificationAssessment.job_id == job_id,
            )
        )
        rss = session.scalar(
            select(RequirementSourceSnapshot).where(RequirementSourceSnapshot.job_id == job_id)
        )
    assert rss is not None
    assert assessment.requirement_source_hash == rss.source_hash


def test_requirement_source_snapshot_idempotent(runtime: Runtime) -> None:
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.decompose_job(job_id)
    runtime.evaluation.decompose_job(job_id)

    with runtime.factory.begin() as session:
        count = len(
            list(
                session.scalars(
                    select(RequirementSourceSnapshot).where(
                        RequirementSourceSnapshot.job_id == job_id
                    )
                )
            )
        )
    assert count == 1


# ---------------------------------------------------------------------------
# Assessment provenance
# ---------------------------------------------------------------------------


def test_assessment_has_snapshot_id(runtime: Runtime, resume_path: Path) -> None:
    candidate_id = "cand-snap-id"
    runtime.profiles.ingest_resume(candidate_id, resume_path)
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        assessment = session.scalar(
            select(QualificationAssessment).where(
                QualificationAssessment.candidate_id == candidate_id,
                QualificationAssessment.job_id == job_id,
            )
        )
    assert assessment.requirement_source_snapshot_id is not None


def test_assessment_has_derivation_record_id(runtime: Runtime, resume_path: Path) -> None:
    candidate_id = "cand-deriv-id"
    runtime.profiles.ingest_resume(candidate_id, resume_path)
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        assessment = session.scalar(
            select(QualificationAssessment).where(
                QualificationAssessment.candidate_id == candidate_id,
                QualificationAssessment.job_id == job_id,
            )
        )
    assert assessment.derivation_record_id is not None


def test_derivation_inputs_referential_integrity(runtime: Runtime, resume_path: Path) -> None:
    candidate_id = "cand-deriv-inputs"
    runtime.profiles.ingest_resume(candidate_id, resume_path)
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        assessment = session.scalar(
            select(QualificationAssessment).where(
                QualificationAssessment.candidate_id == candidate_id,
                QualificationAssessment.job_id == job_id,
            )
        )
        derivation = session.get(DerivationRecord, assessment.derivation_record_id)
        inputs = list(
            session.scalars(
                select(DerivationInput).where(DerivationInput.derivation_record_id == derivation.id)
            )
        )
    assert derivation is not None
    assert derivation.engine_version == "evaluation-v1"
    assert len(inputs) >= 2
    for inp in inputs:
        filled = [
            v
            for v in [
                inp.profile_version_id,
                inp.preference_version_id,
                inp.requirement_source_snapshot_id,
                inp.job_description_snapshot_id,
                inp.template_id,
            ]
            if v is not None
        ]
        assert len(filled) == 1, f"Expected exactly 1 populated FK, got {filled}"


def test_historical_assessment_without_snapshot_remains_valid(
    runtime: Runtime, resume_path: Path
) -> None:
    """Pre-P3 assessments with NULL snapshot FKs are not corrupt."""
    candidate_id = "cand-historical"
    runtime.profiles.ingest_resume(candidate_id, resume_path)
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        assessment = session.scalar(
            select(QualificationAssessment).where(
                QualificationAssessment.candidate_id == candidate_id,
                QualificationAssessment.job_id == job_id,
            )
        )
        original_hash = assessment.requirement_source_hash
        assessment.requirement_source_snapshot_id = None
        assessment.derivation_record_id = None

    with runtime.factory.begin() as session:
        assessment = session.scalar(
            select(QualificationAssessment).where(
                QualificationAssessment.candidate_id == candidate_id,
                QualificationAssessment.job_id == job_id,
            )
        )
    assert assessment.requirement_source_hash == original_hash
    assert assessment.requirement_source_snapshot_id is None


def test_repeated_evaluation_no_duplicate_assessment(runtime: Runtime, resume_path: Path) -> None:
    candidate_id = "cand-repeated"
    runtime.profiles.ingest_resume(candidate_id, resume_path)
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.assess(candidate_id, job_id)
    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        count = len(
            list(
                session.scalars(
                    select(QualificationAssessment).where(
                        QualificationAssessment.candidate_id == candidate_id,
                        QualificationAssessment.job_id == job_id,
                    )
                )
            )
        )
    assert count == 1


def test_full_provenance_lifecycle(runtime: Runtime, resume_path: Path) -> None:
    """Full lifecycle: assess → change description → re-assess; original assessment unchanged."""
    candidate_id = "cand-lifecycle"
    runtime.profiles.ingest_resume(candidate_id, resume_path)
    with runtime.factory.begin() as session:
        job = _make_job(session, "Python developer needed.")
        job_id = job.id

    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        a1 = session.scalar(
            select(QualificationAssessment).where(
                QualificationAssessment.candidate_id == candidate_id,
                QualificationAssessment.job_id == job_id,
            )
        )
        a1_snap_id = a1.requirement_source_snapshot_id
        a1_hash = a1.requirement_source_hash
        a1_deriv_id = a1.derivation_record_id
        orig_snap = session.get(RequirementSourceSnapshot, a1_snap_id)
        orig_snap_hash = orig_snap.source_hash

    with runtime.factory.begin() as session:
        job = session.get(Job, job_id)
        job.description_text = "Python and Go developer with 5+ years experience needed."

    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        # Both assessments exist
        assessments = list(
            session.scalars(
                select(QualificationAssessment).where(
                    QualificationAssessment.candidate_id == candidate_id,
                    QualificationAssessment.job_id == job_id,
                )
            )
        )
        assert len(assessments) == 2

        # Reload original assessment — unchanged
        a1_reloaded = next(a for a in assessments if a.id == a1.id)
        assert a1_reloaded.requirement_source_hash == a1_hash
        assert a1_reloaded.requirement_source_snapshot_id == a1_snap_id
        assert a1_reloaded.derivation_record_id == a1_deriv_id

        # Original snapshot still has original hash
        orig_snap_reloaded = session.get(RequirementSourceSnapshot, a1_snap_id)
        assert orig_snap_reloaded.source_hash == orig_snap_hash

        # New assessment references a different snapshot
        a2 = next(a for a in assessments if a.id != a1.id)
        assert a2.requirement_source_snapshot_id != a1_snap_id
        new_snap = session.get(RequirementSourceSnapshot, a2.requirement_source_snapshot_id)
        assert new_snap.source_hash != orig_snap_hash

        # Two description snapshots and two req source snapshots
        desc_count = len(
            list(
                session.scalars(
                    select(JobDescriptionSnapshot).where(JobDescriptionSnapshot.job_id == job_id)
                )
            )
        )
        rss_count = len(
            list(
                session.scalars(
                    select(RequirementSourceSnapshot).where(
                        RequirementSourceSnapshot.job_id == job_id
                    )
                )
            )
        )
        assert desc_count == 2
        assert rss_count == 2

        # Original derivation record still intact with its inputs
        orig_deriv = session.get(DerivationRecord, a1_deriv_id)
        assert orig_deriv is not None
        orig_inputs = list(
            session.scalars(
                select(DerivationInput).where(DerivationInput.derivation_record_id == a1_deriv_id)
            )
        )
        assert len(orig_inputs) >= 2


def test_derivation_inputs_all_reference_existing_rows(runtime: Runtime, resume_path: Path) -> None:
    """Every non-null FK in DerivationInput points to an existing row."""
    candidate_id = "cand-di-ref"
    runtime.profiles.ingest_resume(candidate_id, resume_path)
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        from cairn.database.models import PreferenceVersion, ProfileVersion

        for inp in session.scalars(select(DerivationInput)):
            if inp.profile_version_id:
                assert session.get(ProfileVersion, inp.profile_version_id) is not None
            if inp.preference_version_id:
                assert session.get(PreferenceVersion, inp.preference_version_id) is not None
            if inp.requirement_source_snapshot_id:
                assert (
                    session.get(RequirementSourceSnapshot, inp.requirement_source_snapshot_id)
                    is not None
                )
            if inp.job_description_snapshot_id:
                assert (
                    session.get(JobDescriptionSnapshot, inp.job_description_snapshot_id) is not None
                )


def test_no_orphaned_derivation_inputs(runtime: Runtime, resume_path: Path) -> None:
    """Every DerivationInput.derivation_record_id points to an existing DerivationRecord."""
    candidate_id = "cand-no-orphan"
    runtime.profiles.ingest_resume(candidate_id, resume_path)
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        for inp in session.scalars(select(DerivationInput)):
            assert session.get(DerivationRecord, inp.derivation_record_id) is not None


def test_duplicate_assessment_does_not_create_duplicate_derivation(
    runtime: Runtime, resume_path: Path
) -> None:
    candidate_id = "cand-no-dup-deriv"
    runtime.profiles.ingest_resume(candidate_id, resume_path)
    with runtime.factory.begin() as session:
        job = _make_job(session)
        job_id = job.id

    runtime.evaluation.assess(candidate_id, job_id)
    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        deriv_count = len(list(session.scalars(select(DerivationRecord))))
    assert deriv_count == 1


def test_changed_description_produces_new_assessment(runtime: Runtime, resume_path: Path) -> None:
    candidate_id = "cand-changed-desc"
    runtime.profiles.ingest_resume(candidate_id, resume_path)
    with runtime.factory.begin() as session:
        job = _make_job(session, "Python developer needed.")
        job_id = job.id

    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        job = session.get(Job, job_id)
        job.description_text = "Python and Rust developer needed with 5+ years experience."

    runtime.evaluation.assess(candidate_id, job_id)

    with runtime.factory.begin() as session:
        assessment_count = len(
            list(
                session.scalars(
                    select(QualificationAssessment).where(
                        QualificationAssessment.candidate_id == candidate_id,
                        QualificationAssessment.job_id == job_id,
                    )
                )
            )
        )
        snap_count = len(
            list(
                session.scalars(
                    select(RequirementSourceSnapshot).where(
                        RequirementSourceSnapshot.job_id == job_id
                    )
                )
            )
        )
    assert assessment_count == 2
    assert snap_count == 2
