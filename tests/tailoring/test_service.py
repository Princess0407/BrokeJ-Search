from __future__ import annotations

from pathlib import Path

import pytest

from cairn.core.exceptions import NotFoundError
from cairn.runtime import Runtime

from .helpers import seed_candidate, seed_job


def test_generate_produces_result(runtime: Runtime, resume_path: Path) -> None:
    seed_candidate(runtime, resume_path)
    job_id = seed_job(runtime, required_skills=["Python"])
    result = runtime.tailoring.generate("candidate", job_id)
    assert result.resume_id
    assert result.candidate_id == "candidate"
    assert result.job_id == job_id
    assert result.approval_status == "pending_review"
    assert result.compilation.status in ("no_template", "no_compiler", "succeeded", "failed")


def test_generate_idempotent(runtime: Runtime, resume_path: Path) -> None:
    seed_candidate(runtime, resume_path)
    job_id = seed_job(runtime, required_skills=["Python"])
    r1 = runtime.tailoring.generate("candidate", job_id)
    r2 = runtime.tailoring.generate("candidate", job_id)
    assert r1.resume_id == r2.resume_id


def test_approve_marks_approved(runtime: Runtime, resume_path: Path) -> None:
    seed_candidate(runtime, resume_path)
    job_id = seed_job(runtime)
    r = runtime.tailoring.generate("candidate", job_id)
    approved = runtime.tailoring.approve(r.resume_id)
    assert approved.approval_status == "approved"


def test_approved_resume_not_overwritten(runtime: Runtime, resume_path: Path) -> None:
    seed_candidate(runtime, resume_path)
    job_id = seed_job(runtime)
    r = runtime.tailoring.generate("candidate", job_id)
    runtime.tailoring.approve(r.resume_id)
    # generate again — should return same approved record
    r2 = runtime.tailoring.generate("candidate", job_id)
    assert r2.resume_id == r.resume_id
    assert r2.approval_status == "approved"


def test_reject_marks_rejected(runtime: Runtime, resume_path: Path) -> None:
    seed_candidate(runtime, resume_path)
    job_id = seed_job(runtime)
    r = runtime.tailoring.generate("candidate", job_id)
    rejected = runtime.tailoring.reject(r.resume_id, reason="wrong stack")
    assert rejected.approval_status == "rejected"


def test_reject_approved_raises(runtime: Runtime, resume_path: Path) -> None:
    seed_candidate(runtime, resume_path)
    job_id = seed_job(runtime)
    r = runtime.tailoring.generate("candidate", job_id)
    runtime.tailoring.approve(r.resume_id)
    with pytest.raises(ValueError, match="approved"):
        runtime.tailoring.reject(r.resume_id)


def test_generate_unknown_candidate_raises(runtime: Runtime) -> None:
    job_id = seed_job(runtime)
    with pytest.raises(NotFoundError):
        runtime.tailoring.generate("no-such-candidate", job_id)


def test_generate_unknown_job_raises(runtime: Runtime, resume_path: Path) -> None:
    seed_candidate(runtime, resume_path)
    with pytest.raises(NotFoundError):
        runtime.tailoring.generate("candidate", "no-such-job")


def test_get_returns_result(runtime: Runtime, resume_path: Path) -> None:
    seed_candidate(runtime, resume_path)
    job_id = seed_job(runtime)
    r = runtime.tailoring.generate("candidate", job_id)
    fetched = runtime.tailoring.get(r.resume_id)
    assert fetched.resume_id == r.resume_id


def test_list_for_candidate(runtime: Runtime, resume_path: Path) -> None:
    seed_candidate(runtime, resume_path)
    job_id1 = seed_job(runtime, title="Job A")
    job_id2 = seed_job(runtime, title="Job B")
    runtime.tailoring.generate("candidate", job_id1)
    runtime.tailoring.generate("candidate", job_id2)
    resumes = runtime.tailoring.list_for_candidate("candidate")
    assert len(resumes) == 2


def test_generate_records_provenance_via_derivation_record(
    runtime: Runtime, resume_path: Path
) -> None:
    """P5<->P3 integration: a generated resume must be explainable — which
    profile version produced it — through a relational derivation_records
    row, the same mechanism qualification_assessments already uses."""
    from sqlalchemy import select

    from cairn.database.models import DerivationInput, DerivationRecord

    seed_candidate(runtime, resume_path)
    job_id = seed_job(runtime, required_skills=["Python"])
    result = runtime.tailoring.generate("candidate", job_id)

    assert result.derivation_record_id is not None
    with runtime.factory() as session:
        record = session.get(DerivationRecord, result.derivation_record_id)
        assert record is not None
        assert record.engine_version == result.engine_version
        inputs = list(
            session.scalars(
                select(DerivationInput).where(DerivationInput.derivation_record_id == record.id)
            )
        )
        assert any(i.profile_version_id == result.profile_version_id for i in inputs)
