"""Tests for LaTeX escaping and template rendering."""

from __future__ import annotations

from pathlib import Path

import pytest

from brokej_search.tailoring.engine import ENGINE_VERSION
from brokej_search.tailoring.latex_adapter import (
    LatexAdapter,
    TemplateRenderError,
    escape_latex,
)
from brokej_search.tailoring.schemas import (
    SelectedEntity,
    SelectedSkill,
    TailoringPlan,
)


def _minimal_plan() -> TailoringPlan:
    return TailoringPlan(
        candidate_id="c1",
        job_id="j1",
        profile_version_id="pv1",
        engine_version=ENGINE_VERSION,
    )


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


def test_render_no_template_returns_none() -> None:
    adapter = LatexAdapter()
    result = adapter.render(_minimal_plan(), None, {})
    assert result is None


def test_render_missing_template_path_returns_none(tmp_path: Path) -> None:
    adapter = LatexAdapter()
    result = adapter.render(_minimal_plan(), tmp_path / "nonexistent.tex", {})
    assert result is None


def test_render_template_without_markers_raises(tmp_path: Path) -> None:
    template = tmp_path / "resume.tex"
    template.write_text(r"\documentclass{article}\begin{document}Hello\end{document}")
    adapter = LatexAdapter()
    with pytest.raises(TemplateRenderError, match="markers"):
        adapter.render(_minimal_plan(), template, {})


def test_render_replaces_all_markers(tmp_path: Path) -> None:
    template = tmp_path / "resume.tex"
    template.write_text(
        "%%BROKEJ:header%%\n%%BROKEJ:summary%%\n%%BROKEJ:experience%%\n"
        "%%BROKEJ:projects%%\n%%BROKEJ:education%%\n%%BROKEJ:skills%%"
    )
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
            )
        ],
        selected_skills=[
            SelectedSkill(
                skill_name="Python",
                evidence_classification="direct",
                verification_status="resume_extracted",
                supporting_entity_ids=["e1"],
            )
        ],
    )
    adapter = LatexAdapter()
    result = adapter.render(plan, template, {"professional_name": "Jane Doe"})
    assert result is not None
    assert "%%BROKEJ:" not in result
    assert "Jane Doe" in result
    assert "Built a system using Python" in result
    assert "Python" in result


def test_original_template_unchanged(tmp_path: Path) -> None:
    original = "%%BROKEJ:header%%\n%%BROKEJ:skills%%"
    template = tmp_path / "resume.tex"
    template.write_text(original)
    adapter = LatexAdapter()
    adapter.render(_minimal_plan(), template, {})
    assert template.read_text() == original


def test_render_long_statements_no_crash(tmp_path: Path) -> None:
    template = tmp_path / "resume.tex"
    template.write_text("%%BROKEJ:experience%%")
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
    adapter = LatexAdapter()
    result = adapter.render(plan, template, {})
    assert result is not None
    assert len(result) > 1000


def test_special_chars_in_candidate_name_escaped(tmp_path: Path) -> None:
    template = tmp_path / "resume.tex"
    template.write_text("%%BROKEJ:header%%")
    adapter = LatexAdapter()
    result = adapter.render(_minimal_plan(), template, {"professional_name": "O'Brien & Co_Ltd"})
    assert result is not None
    assert "&" not in result.replace(r"\&", "")
    assert r"\&" in result
