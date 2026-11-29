"""Tests for LaTeX escaping and template rendering."""

from __future__ import annotations

from pathlib import Path

import pytest

from cairn.tailoring.engine import ENGINE_VERSION
from cairn.tailoring.latex_adapter import (
    LatexAdapter,
    TemplateRenderError,
    _fmt_date_range,
    escape_latex,
)
from cairn.tailoring.schemas import (
    SelectedEntity,
    SelectedSkill,
    TailoringPlan,
)

_ALL_MARKERS = (
    "%%BROKEJ:header%%\n"
    "%%BROKEJ:summary%%\n"
    "%%BROKEJ:skills%%\n"
    "%%BROKEJ:experience%%\n"
    "%%BROKEJ:projects%%\n"
    "%%BROKEJ:open_source%%\n"
    "%%BROKEJ:achievements%%\n"
    "%%BROKEJ:education%%"
)


def _minimal_plan() -> TailoringPlan:
    return TailoringPlan(
        candidate_id="c1",
        job_id="j1",
        profile_version_id="pv1",
        engine_version=ENGINE_VERSION,
    )


def _write_template(tmp_path: Path, content: str) -> Path:
    p = tmp_path / "resume.tex"
    p.write_text(content)
    return p


# ------------------------------------------------------------------ #
# Escaping                                                             #
# ------------------------------------------------------------------ #


def test_escape_latex_special_chars() -> None:
    assert escape_latex("100% & $10 #1 _a {b} ~x ^2 \\cmd") == (
        r"100\% \& \$10 \#1 \_a \{b\} \textasciitilde{}x \textasciicircum{}2 \textbackslash{}cmd"
    )


def test_escape_latex_lt_gt() -> None:
    assert escape_latex("<html>") == r"\textless{}html\textgreater{}"


def test_escape_prevents_command_injection() -> None:
    malicious = r"\textbf{injected}"
    escaped = escape_latex(malicious)
    assert r"\textbf" not in escaped
    assert r"\textbackslash{}" in escaped


# ------------------------------------------------------------------ #
# No template / missing template                                       #
# ------------------------------------------------------------------ #


def test_render_no_template_returns_none() -> None:
    adapter = LatexAdapter()
    result = adapter.render(_minimal_plan(), None, {})
    assert result is None


def test_render_missing_template_path_returns_none(tmp_path: Path) -> None:
    adapter = LatexAdapter()
    result = adapter.render(_minimal_plan(), tmp_path / "nonexistent.tex", {})
    assert result is None


def test_render_template_without_markers_raises(tmp_path: Path) -> None:
    content = r"\documentclass{article}\begin{document}Hello\end{document}"
    template = _write_template(tmp_path, content)
    adapter = LatexAdapter()
    with pytest.raises(TemplateRenderError, match="markers"):
        adapter.render(_minimal_plan(), template, {})


# ------------------------------------------------------------------ #
# All 8 markers replaced                                               #
# ------------------------------------------------------------------ #


def test_render_replaces_all_eight_markers(tmp_path: Path) -> None:
    template = _write_template(tmp_path, _ALL_MARKERS)
    adapter = LatexAdapter()
    result = adapter.render(_minimal_plan(), template, {"professional_name": "Jane Doe"})
    assert result is not None
    assert "%%BROKEJ:" not in result


def test_render_header_marker(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:header%%")
    adapter = LatexAdapter()
    result = adapter.render(
        _minimal_plan(),
        template,
        {"professional_name": "Jane Doe", "email": "jane@example.com"},
    )
    assert result is not None
    assert "Jane Doe" in result
    assert "jane@example.com" in result or r"\faEnvelope" in result


def test_render_summary_marker(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:summary%%")
    plan = TailoringPlan(
        candidate_id="c1",
        job_id="j1",
        profile_version_id="pv1",
        engine_version=ENGINE_VERSION,
        objective_summary="Expert in distributed systems.",
    )
    result = LatexAdapter().render(plan, template, {})
    assert result is not None
    assert "Expert in distributed systems" in result


def test_render_skills_marker_groups_by_category(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:skills%%")
    plan = TailoringPlan(
        candidate_id="c1",
        job_id="j1",
        profile_version_id="pv1",
        engine_version=ENGINE_VERSION,
        selected_skills=[
            SelectedSkill(
                skill_name="Python",
                evidence_classification="direct",
                verification_status="resume_extracted",
                supporting_entity_ids=[],
                category="programming_language",
            ),
            SelectedSkill(
                skill_name="Git",
                evidence_classification="direct",
                verification_status="resume_extracted",
                supporting_entity_ids=[],
                category="developer_tool",
            ),
        ],
    )
    result = LatexAdapter().render(plan, template, {})
    assert result is not None
    assert "Python" in result
    assert "Git" in result
    assert r"\textbf{" in result


def test_render_experience_marker_uses_metadata(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:experience%%")
    plan = TailoringPlan(
        candidate_id="c1",
        job_id="j1",
        profile_version_id="pv1",
        engine_version=ENGINE_VERSION,
        selected_experiences=[
            SelectedEntity(
                entity_id="e1",
                entity_type="experience",
                display_order=0,
                statements=["Built a system using Python"],
                relevance_score=0.9,
                supporting_requirements=[],
                metadata={
                    "role": "Software Engineer",
                    "organization": "Acme Corp",
                    "location": "Remote",
                    "work_arrangement": "remote",
                    "start_date": "2025-06-01",
                    "end_date": "2025-12-01",
                },
            )
        ],
    )
    result = LatexAdapter().render(plan, template, {})
    assert result is not None
    assert "Software Engineer" in result
    assert "Acme Corp" in result
    assert "Built a system using Python" in result
    assert "Jun 2025" in result


def test_render_projects_marker(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:projects%%")
    plan = TailoringPlan(
        candidate_id="c1",
        job_id="j1",
        profile_version_id="pv1",
        engine_version=ENGINE_VERSION,
        selected_projects=[
            SelectedEntity(
                entity_id="p1",
                entity_type="project",
                display_order=0,
                statements=["Shipped to PyPI with 94% test coverage"],
                relevance_score=0.8,
                supporting_requirements=[],
                metadata={
                    "name": "traceroute-vis",
                    "short_description": "Network Path Visualisation Dashboard",
                    "repository_url": "https://github.com/alex-dev/traceroute-vis",
                },
            )
        ],
    )
    result = LatexAdapter().render(plan, template, {})
    assert result is not None
    assert "traceroute-vis" in result
    assert "Network Path Visualisation Dashboard" in result
    assert r"\repobar{" in result


def test_render_open_source_marker_single_statement(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:open_source%%")
    plan = TailoringPlan(
        candidate_id="c1",
        job_id="j1",
        profile_version_id="pv1",
        engine_version=ENGINE_VERSION,
        selected_open_source=[
            SelectedEntity(
                entity_id="o1",
                entity_type="contribution",
                display_order=0,
                statements=["Added legend support for 2D diagram types"],
                relevance_score=0.5,
                supporting_requirements=[],
                metadata={
                    "repository": "example-org/netlib",
                    "evidence_url": "https://github.com/example-org/netlib/pull/5",
                    "contribution_type": "pull_request",
                },
            )
        ],
    )
    result = LatexAdapter().render(plan, template, {})
    assert result is not None
    assert "example-org/netlib" in result
    assert "Added legend support" in result


def test_render_open_source_marker_multiple_statements_uses_itemize(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:open_source%%")
    plan = TailoringPlan(
        candidate_id="c1",
        job_id="j1",
        profile_version_id="pv1",
        engine_version=ENGINE_VERSION,
        selected_open_source=[
            SelectedEntity(
                entity_id="o1",
                entity_type="contribution",
                display_order=0,
                statements=["PR #58 -- Fixed credential leakage", "PR #40 -- Added auth"],
                relevance_score=0.7,
                supporting_requirements=[],
                metadata={"repository": "fictorg/datastream"},
            )
        ],
    )
    result = LatexAdapter().render(plan, template, {})
    assert result is not None
    assert r"\begin{itemize}" in result
    assert "PR" in result


def test_render_achievements_marker(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:achievements%%")
    plan = TailoringPlan(
        candidate_id="c1",
        job_id="j1",
        profile_version_id="pv1",
        engine_version=ENGINE_VERSION,
        selected_achievements=[
            SelectedEntity(
                entity_id="a1",
                entity_type="achievement",
                display_order=0,
                statements=[],
                relevance_score=0.5,
                supporting_requirements=[],
                metadata={
                    "name": "FooBar Foundation Scholar 2025",
                    "description": "Selected from 400 applicants in a competitive process.",
                },
            )
        ],
    )
    result = LatexAdapter().render(plan, template, {})
    assert result is not None
    assert "FooBar Foundation Scholar 2025" in result
    assert "Selected from 400 applicants" in result


def test_render_education_marker(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:education%%")
    plan = TailoringPlan(
        candidate_id="c1",
        job_id="j1",
        profile_version_id="pv1",
        engine_version=ENGINE_VERSION,
        selected_education=[
            SelectedEntity(
                entity_id="ed1",
                entity_type="education",
                display_order=0,
                statements=[],
                relevance_score=0.5,
                supporting_requirements=[],
                metadata={
                    "institution": "Springfield Technical University",
                    "degree": "BSc Computer Science",
                    "discipline": None,
                    "location": "Springfield, XY",
                    "start_date": "2022-09-01",
                    "end_date": "2026-05-01",
                    "expected_graduation": True,
                },
            )
        ],
    )
    result = LatexAdapter().render(plan, template, {})
    assert result is not None
    assert "Springfield Technical University" in result
    assert "BSc Computer Science" in result
    assert "Expected" in result


# ------------------------------------------------------------------ #
# Template integrity                                                   #
# ------------------------------------------------------------------ #


def test_original_template_unchanged(tmp_path: Path) -> None:
    template = _write_template(tmp_path, _ALL_MARKERS)
    original = template.read_text()
    LatexAdapter().render(_minimal_plan(), template, {})
    assert template.read_text() == original


def test_render_long_statements_no_crash(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:experience%%")
    long_stmt = "word " * 500
    plan = TailoringPlan(
        candidate_id="c1",
        job_id="j1",
        profile_version_id="pv1",
        engine_version=ENGINE_VERSION,
        selected_experiences=[
            SelectedEntity(
                entity_id="e1",
                entity_type="experience",
                display_order=0,
                statements=[long_stmt] * 20,
                relevance_score=0.5,
                supporting_requirements=[],
            )
        ],
    )
    result = LatexAdapter().render(plan, template, {})
    assert result is not None
    assert len(result) > 1000


def test_special_chars_in_candidate_name_escaped(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:header%%")
    adapter = LatexAdapter()
    result = adapter.render(_minimal_plan(), template, {"professional_name": "O'Brien & Co_Ltd"})
    assert result is not None
    assert "&" not in result.replace(r"\&", "")
    assert r"\&" in result


def test_unknown_marker_raises(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:nonexistent%%")
    with pytest.raises(TemplateRenderError, match="Unknown section marker"):
        LatexAdapter().render(_minimal_plan(), template, {})


def test_duplicate_marker_replaced_consistently(tmp_path: Path) -> None:
    template = _write_template(tmp_path, "%%BROKEJ:summary%%\n---\n%%BROKEJ:summary%%")
    plan = TailoringPlan(
        candidate_id="c1",
        job_id="j1",
        profile_version_id="pv1",
        engine_version=ENGINE_VERSION,
        objective_summary="Same text both times.",
    )
    result = LatexAdapter().render(plan, template, {})
    assert result is not None
    assert result.count("Same text both times") == 2


# ------------------------------------------------------------------ #
# Date formatting                                                      #
# ------------------------------------------------------------------ #


def test_fmt_date_range_with_expected() -> None:
    result = _fmt_date_range("2023-08-01", "2027-05-01", expected=True)
    assert "Expected" in result
    assert "Aug 2023" in result


def test_fmt_date_range_no_end_shows_present() -> None:
    result = _fmt_date_range("2024-01-01", None)
    assert "Present" in result


def test_fmt_date_range_empty_start() -> None:
    assert _fmt_date_range(None, "2025-01-01") == ""
