"""Tests that the tailoring engine never fabricates content."""

from __future__ import annotations

from pathlib import Path

from brokej_search.runtime import Runtime

from .helpers import seed_candidate, seed_job


def test_statements_used_verbatim(runtime: Runtime, resume_path: Path) -> None:
    """Statements in the plan come verbatim from entity_statements, never modified."""
    seed_candidate(runtime, resume_path)
    job_id = seed_job(runtime, required_skills=["Python"])
    result = runtime.tailoring.generate("candidate", job_id)
    plan = result.change_report.plan

    # Pull raw statements from DB for all included entities
    from sqlalchemy import select

    from brokej_search.database.models import EntityStatement

    with runtime.factory() as session:
        all_statement_texts = {s.text for s in session.scalars(select(EntityStatement))}

    for entity in plan.selected_experiences + plan.selected_projects + plan.selected_education:
        for stmt in entity.statements:
            # stmt must be a verbatim statement from some entity
            assert stmt in all_statement_texts, f"Statement not found in DB: {stmt[:80]!r}"


def test_unsupported_requirements_flagged_not_fabricated(
    runtime: Runtime, resume_path: Path
) -> None:
    """Requirements with no evidence appear in missing/unsupported, not in coverage as satisfied."""
    seed_candidate(runtime, resume_path)
    job_id = seed_job(
        runtime,
        required_skills=["COBOL"],  # candidate definitely doesn't have this
        description="Must have 10 years COBOL mainframe experience.",
    )
    result = runtime.tailoring.generate("candidate", job_id)
    plan = result.change_report.plan

    # COBOL should NOT appear as satisfied
    satisfied = [c for c in plan.requirements_addressed if c.coverage_status == "satisfied"]
    assert not any("COBOL" in c.requirement_text for c in satisfied)

    # It should appear as missing or unsupported
    all_missing_texts = plan.requirements_missing + plan.requirements_unsupported
    assert any("COBOL" in t or "COBOL" in t for t in all_missing_texts) or any(
        c.coverage_status in ("missing", "unsupported")
        for c in plan.requirements_addressed
        if "COBOL" in c.requirement_text
    )


def test_skills_only_from_profile(runtime: Runtime, resume_path: Path) -> None:
    """Skills in the plan come only from the candidate's profile_skills."""
    seed_candidate(runtime, resume_path)
    job_id = seed_job(runtime, required_skills=["Python", "Docker"])
    result = runtime.tailoring.generate("candidate", job_id)
    plan = result.change_report.plan

    from sqlalchemy import select

    from brokej_search.database.models import Candidate, ProfileSkill, SkillCatalog

    with runtime.factory() as session:
        candidate = session.get(Candidate, "candidate")
        db_skill_names = {
            row.canonical_name.casefold()
            for row in session.scalars(
                select(SkillCatalog)
                .join(ProfileSkill, ProfileSkill.skill_id == SkillCatalog.id)
                .where(ProfileSkill.profile_version_id == candidate.current_profile_version_id)
            )
        }

    for skill in plan.selected_skills:
        assert skill.skill_name.casefold() in db_skill_names, (
            f"Invented skill not from profile: {skill.skill_name!r}"
        )


def test_no_fabricated_requirements_addressed(runtime: Runtime, resume_path: Path) -> None:
    """Coverage status 'satisfied' only appears when there's a real supporting entity."""
    seed_candidate(runtime, resume_path)
    job_id = seed_job(runtime, required_skills=["Python"])
    result = runtime.tailoring.generate("candidate", job_id)
    plan = result.change_report.plan

    for coverage in plan.requirements_addressed:
        if coverage.coverage_status == "satisfied":
            assert coverage.supporting_entity_ids, (
                f"'satisfied' coverage with no supporting entities: {coverage.requirement_text!r}"
            )
