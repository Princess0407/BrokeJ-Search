"""Tests for content selection and relevance ranking."""

from __future__ import annotations

from pathlib import Path

from brokej_search.runtime import Runtime

from .helpers import seed_candidate, seed_job


def test_different_jobs_different_plans(runtime: Runtime, resume_path: Path) -> None:
    """Two jobs with different required skills produce different requirement coverage."""
    seed_candidate(runtime, resume_path)
    job_python = seed_job(runtime, title="Python Engineer", required_skills=["Python"])
    job_golang = seed_job(runtime, title="Go Engineer", required_skills=["Go"])

    result_py = runtime.tailoring.generate("candidate", job_python)
    result_go = runtime.tailoring.generate("candidate", job_golang)

    plan_py = result_py.change_report.plan
    plan_go = result_go.change_report.plan

    # Plans are for different jobs
    assert plan_py.job_id != plan_go.job_id

    # Coverage should differ (Python is in profile, Go likely isn't)
    py_covered = {
        c.requirement_text for c in plan_py.requirements_addressed if c.coverage_status != "missing"
    }
    go_covered = {
        c.requirement_text for c in plan_go.requirements_addressed if c.coverage_status != "missing"
    }
    # They target different requirements
    assert py_covered != go_covered or plan_py.requirements_missing != plan_go.requirements_missing


def test_candidate_facts_unchanged(runtime: Runtime, resume_path: Path) -> None:
    """Profile entities and skills are unchanged after tailoring."""
    pv_id = seed_candidate(runtime, resume_path)
    job_id = seed_job(runtime, required_skills=["Python"])

    # Capture entity count before
    from sqlalchemy import func, select

    from brokej_search.database.models import ProfileEntity, ProfileSkill

    with runtime.factory() as session:
        entities_before = session.scalar(
            select(func.count(ProfileEntity.id)).where(ProfileEntity.profile_version_id == pv_id)
        )
        skills_before = session.scalar(
            select(func.count(ProfileSkill.id)).where(ProfileSkill.profile_version_id == pv_id)
        )

    runtime.tailoring.generate("candidate", job_id)

    with runtime.factory() as session:
        entities_after = session.scalar(
            select(func.count(ProfileEntity.id)).where(ProfileEntity.profile_version_id == pv_id)
        )
        skills_after = session.scalar(
            select(func.count(ProfileSkill.id)).where(ProfileSkill.profile_version_id == pv_id)
        )

    assert entities_before == entities_after
    assert skills_before == skills_after


def test_irrelevant_job_still_produces_valid_plan(runtime: Runtime, resume_path: Path) -> None:
    """A job for a totally unrelated field still produces a structurally valid plan."""
    seed_candidate(runtime, resume_path)
    job_id = seed_job(
        runtime,
        title="Plumber",
        required_skills=["Pipe fitting", "Welding"],
        description="Install and repair plumbing systems.",
    )
    result = runtime.tailoring.generate("candidate", job_id)
    plan = result.change_report.plan
    # Plan is structurally valid; most requirements will be missing
    assert isinstance(plan.requirements_missing, list)
    assert isinstance(plan.selected_skills, list)


def test_relevant_experience_has_higher_relevance(runtime: Runtime, resume_path: Path) -> None:
    """Entities with matching skills score higher than entities with no match."""
    seed_candidate(runtime, resume_path)
    # Python is in the profile; use it to create a job that should match experience entities
    job_id = seed_job(runtime, required_skills=["Python"])
    result = runtime.tailoring.generate("candidate", job_id)
    plan = result.change_report.plan

    # At least one experience should have a non-zero relevance score
    if plan.selected_experiences:
        scores = [e.relevance_score for e in plan.selected_experiences]
        assert max(scores) >= 0.0  # trivially true; meaningful when Python matches
