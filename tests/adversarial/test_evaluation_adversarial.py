"""Adversarial testing programme, section 4: evaluation/provenance invariants.

Reuses tests/integration/test_evaluation.py's `_seed_candidate`/`_seed_job`
helpers rather than duplicating fixture construction. Synthetic data only.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from alembic.config import Config
from sqlalchemy import select

from alembic import command
from cairn.core.config import Settings, get_settings
from cairn.database.models import (
    Candidate,
    DerivationInput,
    DerivationRecord,
    JobRequirement,
    PreferenceItem,
    PreferenceVersion,
    QualificationAssessment,
)
from cairn.runtime import create_runtime
from tests.integration.test_evaluation import _seed_candidate, _seed_job

ROOT = Path(__file__).resolve().parents[2]


def _fresh_runtime(tmp_path: Path, name: str):
    db_path = tmp_path / name / "test.db"
    db_path.parent.mkdir(parents=True)
    database_url = f"sqlite:///{db_path}"
    get_settings.cache_clear()
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    import os

    previous = os.environ.get("CAIRN_DATABASE_URL")
    os.environ["CAIRN_DATABASE_URL"] = database_url
    command.upgrade(config, "head")
    settings = Settings(database_url=database_url, source_storage=tmp_path / name / "sources")
    rt = create_runtime(settings)
    if previous is not None:
        os.environ["CAIRN_DATABASE_URL"] = previous
    else:
        os.environ.pop("CAIRN_DATABASE_URL", None)
    get_settings.cache_clear()
    return rt


def test_identical_inputs_on_independent_databases_produce_identical_results(
    tmp_path: Path,
) -> None:
    """Determinism must hold across process/database boundaries, not just
    within one cached DB row — two separate fresh databases seeded with the
    byte-identical candidate+job data must produce the same recommendation,
    scores, and requirement statuses (everything except the assessment id
    and timestamp, which are intentionally unique per row)."""
    results = []
    for i in range(2):
        rt = _fresh_runtime(tmp_path, f"det-{i}")
        try:
            _seed_candidate(rt, "cand", ["Python", "FastAPI"], graduation_year=2027)
            _seed_job(rt, "job", required=["Python", "FastAPI"], preferred=["Kubernetes"])
            results.append(rt.evaluation.assess("cand", "job"))
        finally:
            rt.engine.dispose()

    first, second = results
    assert first.outcome == second.outcome
    assert first.growth_score == second.growth_score
    assert {k: v.value for k, v in first.scores.items()} == {
        k: v.value for k, v in second.scores.items()
    }
    assert [r.status for r in first.requirements] == [r.status for r in second.requirements]
    assert first.confidence == second.confidence


def test_unrelated_profile_data_does_not_change_the_assessment(runtime) -> None:
    """Adding a skill the job never asked about must not change scores,
    eligibility, or outcome — only requirement-relevant evidence may move
    the needle."""
    _seed_candidate(runtime, "cand-a", ["Python", "FastAPI"], graduation_year=2027)
    _seed_job(runtime, "job-a", required=["Python", "FastAPI"])
    before = runtime.evaluation.assess("cand-a", "job-a")

    _seed_candidate(runtime, "cand-b", ["Python", "FastAPI"], graduation_year=2027)
    with runtime.factory.begin() as session:
        from cairn.database.models import ProfileSkill, SkillCatalog

        candidate = session.get(Candidate, "cand-b")
        catalog = session.scalar(
            select(SkillCatalog).where(SkillCatalog.canonical_name == "Watercolor Painting")
        )
        if not catalog:
            catalog = SkillCatalog(canonical_name="Watercolor Painting", category="hobby")
            session.add(catalog)
            session.flush()
        session.add(
            ProfileSkill(
                profile_version_id=candidate.current_profile_version_id,
                skill_id=catalog.id,
                verification_status="candidate_confirmed",
            )
        )
    _seed_job(runtime, "job-b", required=["Python", "FastAPI"])
    after = runtime.evaluation.assess("cand-b", "job-b")

    assert before.outcome == after.outcome
    assert {k: v.value for k, v in before.scores.items()} == {
        k: v.value for k, v in after.scores.items()
    }


def test_hard_eligibility_failure_overrides_a_perfect_skill_match(runtime) -> None:
    """A candidate with every required skill but a disqualifying hard
    eligibility fact (wrong graduation year) must still be `ineligible` —
    no score combination may compensate for a failed hard-eligibility gate."""
    _seed_candidate(
        runtime, "cand-perfect", ["Python", "FastAPI", "Kubernetes"], graduation_year=2027
    )
    _seed_job(
        runtime,
        "job-strict",
        required=["Python", "FastAPI", "Kubernetes"],
        graduation="Only candidates graduating in 2024 or 2025 are eligible",
    )
    result = runtime.evaluation.assess("cand-perfect", "job-strict")
    assert result.eligibility.status == "failed"
    assert result.outcome == "ineligible"
    # Technical score may still be high -- that's fine, it just must not win.
    technical = result.scores["technical_qualification"].value
    assert technical is not None and technical > 0.8


def test_missing_evidence_is_distinguishable_from_contradictory_evidence(runtime) -> None:
    """A requirement with zero evidence (missing) must not be reported
    alongside one with evidence that actively disqualifies it
    (contradictory) — the two lists in EvaluationResult must stay separate
    classes of fact, never merged into one undifferentiated 'problem' bucket."""
    _seed_candidate(runtime, "cand-mixed", ["Python"], graduation_year=2027)
    _seed_job(
        runtime,
        "job-mixed",
        required=["Python", "Rust"],  # Rust: no evidence at all -> missing
        graduation="Only candidates graduating in 2025 are eligible",  # -> contradictory
    )
    result = runtime.evaluation.assess("cand-mixed", "job-mixed")
    assert any(
        (item.normalized_competency or "").casefold() == "rust"
        for item in result.missing_requirements
    )
    assert result.contradictory_evidence
    missing_ids = {id(item) for item in result.missing_requirements}
    contradictory_ids = {id(item) for item in result.contradictory_evidence}
    assert not missing_ids & contradictory_ids


def test_decompose_job_is_idempotent_and_does_not_duplicate_requirement_rows(runtime) -> None:
    """Calling decompose_job twice for an unchanged job description must not
    create a second set of JobRequirement rows under the same source hash —
    this is the actual mechanism assess() depends on to avoid double work
    and to keep requirement_source_hash meaningful for provenance lookups."""
    _seed_job(runtime, "job-dedup", required=["Python", "Go"])
    first = runtime.evaluation.decompose_job("job-dedup")
    second = runtime.evaluation.decompose_job("job-dedup")
    assert len(first) == len(second)
    with runtime.factory() as session:
        rows = list(
            session.scalars(select(JobRequirement).where(JobRequirement.job_id == "job-dedup"))
        )
        assert len(rows) == len(first)


def test_historical_assessment_result_is_not_retroactively_mutated(runtime) -> None:
    """Changing the candidate's preferences after an assessment was recorded
    must produce a *new* assessment row (different engine_version), and the
    old row's stored `result` JSON must remain byte-identical to what it was
    when first written -- history must be reproducible from its own recorded
    inputs, not silently rewritten by a later profile/preference change."""
    _seed_candidate(runtime, "cand-hist", ["Python"], graduation_year=2027)
    _seed_job(runtime, "job-hist", required=["Python"])
    first = runtime.evaluation.assess("cand-hist", "job-hist")
    with runtime.factory() as session:
        original_row = session.get(QualificationAssessment, first.assessment_id)
        original_result_json = dict(original_row.result)

    with runtime.factory.begin() as session:
        candidate = session.get(Candidate, "cand-hist")
        preference = PreferenceVersion(
            candidate_id="cand-hist",
            version_number=1,
            semantic_hash=hashlib.sha256(b"new-pref").hexdigest(),
            source="candidate",
        )
        session.add(preference)
        session.flush()
        session.add(
            PreferenceItem(
                preference_version_id=preference.id,
                preference_type="role_family",
                value="Backend Engineer",
                state="target",
            )
        )
        candidate.current_preference_version_id = preference.id

    runtime.evaluation.assess("cand-hist", "job-hist")

    with runtime.factory() as session:
        unchanged_row = session.get(QualificationAssessment, first.assessment_id)
        assert dict(unchanged_row.result) == original_result_json
        all_rows = list(session.scalars(select(QualificationAssessment)))
        assert len(all_rows) == 2


def test_no_orphan_derivation_inputs_after_repeated_assessment(runtime) -> None:
    """Every DerivationInput row created during assess() must reference a
    DerivationRecord that actually exists -- verified directly against the
    FK rather than trusting the ORM relationship alone, since SQLite FK
    enforcement must be on for this to mean anything (see conftest/db setup)."""
    _seed_candidate(runtime, "cand-prov", ["Python"], graduation_year=2027)
    _seed_job(runtime, "job-prov", required=["Python"])
    runtime.evaluation.assess("cand-prov", "job-prov")

    with runtime.factory() as session:
        record_ids = {row.id for row in session.scalars(select(DerivationRecord))}
        inputs = list(session.scalars(select(DerivationInput)))
        assert inputs
        for item in inputs:
            assert item.derivation_record_id in record_ids
