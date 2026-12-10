"""
Verify that SQLite FK constraints are enforced at runtime for P3 provenance tables.

PRAGMA foreign_keys=ON is set on every connection in database/base.py:make_engine.
Migration 0006 adds FK constraints for qualification_assessments.requirement_source_snapshot_id
and qualification_assessments.derivation_record_id via batch_alter_table + create_foreign_key.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from cairn.database.models import (
    Candidate,
    DerivationInput,
    DerivationRecord,
    Job,
    QualificationAssessment,
    utcnow,
)
from cairn.runtime import Runtime

# ---------------------------------------------------------------------------
# A. PRAGMA foreign_keys is ON
# ---------------------------------------------------------------------------


def test_pragma_foreign_keys_is_on(runtime: Runtime) -> None:
    with runtime.factory() as session:
        result = session.execute(text("PRAGMA foreign_keys")).scalar()
    assert result == 1, f"Expected PRAGMA foreign_keys=1, got {result}"


# ---------------------------------------------------------------------------
# A. Schema: FK constraints exist in the migrated schema
# ---------------------------------------------------------------------------


def test_fk_constraints_exist_on_qualification_assessments(runtime: Runtime) -> None:
    from sqlalchemy import inspect as sa_inspect

    engine = runtime.engine
    inspector = sa_inspect(engine)
    fks = {
        fk["referred_table"]: tuple(fk["constrained_columns"])
        for fk in inspector.get_foreign_keys("qualification_assessments")
    }
    assert "requirement_source_snapshots" in fks, (
        "No FK to requirement_source_snapshots on qualification_assessments"
    )
    assert fks["requirement_source_snapshots"] == ("requirement_source_snapshot_id",)
    assert "derivation_records" in fks, "No FK to derivation_records on qualification_assessments"
    assert fks["derivation_records"] == ("derivation_record_id",)


# ---------------------------------------------------------------------------
# A. Invalid FK inserts are rejected
# ---------------------------------------------------------------------------


def _make_candidate_and_job(session) -> tuple[Candidate, Job, str]:
    """Returns (candidate, job, real_profile_version_id)."""
    from cairn.database.models import ProfileVersion

    c = Candidate()
    session.add(c)
    session.flush()

    pv = ProfileVersion(
        candidate_id=c.id,
        version_number=1,
        semantic_hash="x" * 64,
        change_summary={},
    )
    session.add(pv)
    session.flush()
    c.current_profile_version_id = pv.id

    j = Job(
        title="T",
        normalized_title="t",
        company_name="Co",
        normalized_company="co",
        listing_url="https://example.com/j",
        description_text="desc",
    )
    session.add(j)
    session.flush()
    return c, j, pv.id


def _bare_assessment(
    candidate: Candidate, job: Job, profile_version_id: str, suffix: str = ""
) -> QualificationAssessment:
    return QualificationAssessment(
        candidate_id=candidate.id,
        job_id=job.id,
        profile_version_id=profile_version_id,
        engine_version=f"eval-v1-test{suffix}",
        requirement_source_hash="a" * 64,
        scores={},
        eligibility={},
        result={},
        confidence=0.5,
        assessed_at=utcnow(),
    )


def test_invalid_requirement_source_snapshot_id_rejected(runtime: Runtime) -> None:
    with pytest.raises(IntegrityError):
        with runtime.factory.begin() as session:
            c, j, pv_id = _make_candidate_and_job(session)
            row = _bare_assessment(c, j, pv_id, "rss")
            row.requirement_source_snapshot_id = "nonexistent-id-00000000000000000000"
            session.add(row)


def test_invalid_derivation_record_id_rejected(runtime: Runtime) -> None:
    with pytest.raises(IntegrityError):
        with runtime.factory.begin() as session:
            c, j, pv_id = _make_candidate_and_job(session)
            row = _bare_assessment(c, j, pv_id, "dr")
            row.derivation_record_id = "nonexistent-id-00000000000000000000"
            session.add(row)


def test_invalid_derivation_input_profile_version_rejected(runtime: Runtime) -> None:
    with pytest.raises(IntegrityError):
        with runtime.factory.begin() as session:
            rec = DerivationRecord(engine_version="evaluation-v1")
            session.add(rec)
            session.flush()
            session.add(
                DerivationInput(
                    derivation_record_id=rec.id,
                    profile_version_id="nonexistent-pv-000000000000000000000",
                )
            )


def test_invalid_derivation_input_record_id_rejected(runtime: Runtime) -> None:
    with pytest.raises(IntegrityError):
        with runtime.factory.begin() as session:
            session.add(
                DerivationInput(
                    derivation_record_id="nonexistent-dr-000000000000000000000",
                    profile_version_id=None,
                )
            )


def test_null_snapshot_fks_are_valid(runtime: Runtime) -> None:
    """NULL values on nullable FKs must not raise IntegrityError, and must
    actually persist as NULL (not silently coerced or dropped) once reloaded
    from a fresh session."""
    with runtime.factory.begin() as session:
        c, j, pv_id = _make_candidate_and_job(session)
        row = _bare_assessment(c, j, pv_id, "null")
        # Both new nullable FK columns are explicitly set to None
        row.requirement_source_snapshot_id = None
        row.derivation_record_id = None
        session.add(row)
        session.flush()
        assessment_id = row.id

    with runtime.factory() as session:
        reloaded = session.get(QualificationAssessment, assessment_id)
        assert reloaded is not None, "Row was not actually persisted"
        assert reloaded.requirement_source_snapshot_id is None
        assert reloaded.derivation_record_id is None


# ---------------------------------------------------------------------------
# B. Snapshot immutability through application operations
# ---------------------------------------------------------------------------


def test_decompose_twice_does_not_mutate_description_snapshot(runtime: Runtime) -> None:
    from sqlalchemy import select

    from cairn.database.models import JobDescriptionSnapshot

    with runtime.factory.begin() as session:
        j = Job(
            title="Eng",
            normalized_title="eng",
            company_name="Co",
            normalized_company="co",
            listing_url="https://example.com/j2",
            description_text="Python developer needed with 3+ years.",
        )
        session.add(j)
        session.flush()
        job_id = j.id

    runtime.evaluation.decompose_job(job_id)
    runtime.evaluation.decompose_job(job_id)

    with runtime.factory() as session:
        snaps = list(
            session.scalars(
                select(JobDescriptionSnapshot).where(JobDescriptionSnapshot.job_id == job_id)
            )
        )
    assert len(snaps) == 1, "Second decompose must not create a second snapshot"
    assert snaps[0].normalized_text == "Python developer needed with 3+ years."


def test_description_change_creates_new_snapshot_original_intact(runtime: Runtime) -> None:
    from sqlalchemy import select

    from cairn.database.models import JobDescriptionSnapshot

    with runtime.factory.begin() as session:
        j = Job(
            title="Dev",
            normalized_title="dev",
            company_name="Corp",
            normalized_company="corp",
            listing_url="https://example.com/j3",
            description_text="Original job description text.",
        )
        session.add(j)
        session.flush()
        job_id = j.id

    runtime.evaluation.decompose_job(job_id)

    with runtime.factory() as session:
        orig = session.scalar(
            select(JobDescriptionSnapshot).where(JobDescriptionSnapshot.job_id == job_id)
        )
        orig_id = orig.id
        orig_hash = orig.content_hash
        orig_text = orig.normalized_text

    # Change description
    with runtime.factory.begin() as session:
        j = session.get(Job, job_id)
        j.description_text = "Updated description with Rust requirements."

    runtime.evaluation.decompose_job(job_id)

    with runtime.factory() as session:
        snaps = list(
            session.scalars(
                select(JobDescriptionSnapshot).where(JobDescriptionSnapshot.job_id == job_id)
            )
        )
        orig_snap = session.get(JobDescriptionSnapshot, orig_id)

    assert len(snaps) == 2
    assert orig_snap.content_hash == orig_hash
    assert orig_snap.normalized_text == orig_text


def test_no_delete_path_exists_for_snapshots(runtime: Runtime) -> None:
    """Snapshot tables have no service-level delete method — immutability is app-enforced."""
    # Verify that EvaluationService and DiscoveryService expose no delete methods
    # for snapshot tables.
    from cairn.discovery.service import DiscoveryService
    from cairn.evaluation.service import EvaluationService

    snapshot_delete_names = {
        name
        for name in dir(EvaluationService)
        if "snapshot" in name.lower() and "delete" in name.lower()
    }
    snapshot_delete_names |= {
        name
        for name in dir(DiscoveryService)
        if "snapshot" in name.lower() and "delete" in name.lower()
    }
    assert not snapshot_delete_names, (
        f"Unexpected snapshot-delete methods found: {snapshot_delete_names}"
    )
