from __future__ import annotations

import re
from pathlib import Path

from .schemas import SelectedEntity, SelectedSkill, TailoringPlan

# Marker pattern: %%BROKEJ:section_name%%
_MARKER_RE = re.compile(r"%%BROKEJ:([a-z_]+)%%")

_LATEX_ESCAPE = str.maketrans(
    {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
        "<": r"\textless{}",
        ">": r"\textgreater{}",
    }
)


def escape_latex(text: str) -> str:
    return text.translate(_LATEX_ESCAPE)


class TemplateRenderError(Exception):
    pass


class LatexAdapter:
    """Renders a TailoringPlan into a .tex string using a template.

    Template must contain %%BROKEJ:section_name%% markers.
    Available sections: header, summary, experience, projects, education, skills.
    All candidate content is escaped before insertion — no LaTeX injection possible.
    """

    def render(
        self,
        plan: TailoringPlan,
        template_path: Path | None,
        candidate_detail: dict,
    ) -> str | None:
        if template_path is None:
            return None
        if not template_path.exists():
            return None

        template = template_path.read_text(encoding="utf-8")
        markers = set(_MARKER_RE.findall(template))

        if not markers:
            # shortcut: template has no markers — cannot safely inject content
            raise TemplateRenderError(
                f"Template at {template_path} has no %%BROKEJ:section%% markers. "
                "Add markers to enable structured content replacement."
            )

        sections = {
            "header": self._render_header(candidate_detail),
            "summary": self._render_summary(plan.objective_summary),
            "experience": self._render_experience(plan.selected_experiences),
            "projects": self._render_projects(plan.selected_projects),
            "education": self._render_education(plan.selected_education),
            "skills": self._render_skills(plan.selected_skills),
        }

        def replace(m: re.Match) -> str:
            key = m.group(1)
            if key not in sections:
                raise TemplateRenderError(f"Unknown section marker: {key!r}")
            return sections[key]

        return _MARKER_RE.sub(replace, template)

    def _render_header(self, detail: dict) -> str:
        name = escape_latex(detail.get("professional_name") or "")
        email = escape_latex(detail.get("email") or "")
        phone = escape_latex(detail.get("phone") or "")
        linkedin = escape_latex(detail.get("linkedin_url") or "")
        github = escape_latex(detail.get("github_url") or "")
        parts = [x for x in [email, phone, linkedin, github] if x]
        contact = " $|$ ".join(parts)
        return f"\\textbf{{\\Large {name}}} \\\\\n{contact}"

    def _render_summary(self, summary: str | None) -> str:
        if not summary:
            return ""
        return escape_latex(summary)

    def _render_experience(self, entities: list[SelectedEntity]) -> str:
        lines: list[str] = []
        for e in entities:
            lines.append(f"% entity:{e.entity_id}")
            if e.statements:
                lines.append(r"\begin{itemize}")
                for stmt in e.statements:
                    lines.append(f"  \\item {escape_latex(stmt)}")
                lines.append(r"\end{itemize}")
        return "\n".join(lines)

    def _render_projects(self, entities: list[SelectedEntity]) -> str:
        return self._render_experience(entities)

    def _render_education(self, entities: list[SelectedEntity]) -> str:
        lines: list[str] = []
        for e in entities:
            lines.append(f"% entity:{e.entity_id}")
            for stmt in e.statements:
                lines.append(escape_latex(stmt))
        return "\n".join(lines)

    def _render_skills(self, skills: list[SelectedSkill]) -> str:
        names = [escape_latex(s.skill_name) for s in skills]
        return ", ".join(names)
