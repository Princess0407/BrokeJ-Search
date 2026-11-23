from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from .schemas import SelectedEntity, SelectedSkill, TailoringPlan

# Marker pattern: %%BROKEJ:section_name%%
_MARKER_RE = re.compile(r"%%BROKEJ:([a-z_]+)%%")

_KNOWN_SECTIONS = frozenset(
    {
        "header",
        "summary",
        "skills",
        "experience",
        "projects",
        "open_source",
        "achievements",
        "education",
    }
)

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


def _escape_url(url: str) -> str:
    """Minimal URL sanitisation: strip characters that break LaTeX command braces."""
    return url.replace("\\", "").replace("{", "").replace("}", "")


def _fmt_date(d: str | None) -> str:
    if not d:
        return ""
    try:
        dt = date.fromisoformat(d)
        return dt.strftime("%b %Y")
    except (ValueError, TypeError):
        return str(d)


def _fmt_date_range(start: str | None, end: str | None, expected: bool = False) -> str:
    if not start:
        return ""
    s = _fmt_date(start)
    if end:
        e = _fmt_date(end)
        suffix = " (Expected)" if expected else ""
        return f"{s} -- {e}{suffix}"
    return f"{s} -- Present"


class TemplateRenderError(Exception):
    pass


class LatexAdapter:
    """Renders a TailoringPlan into a .tex string using a template.

    Template must contain %%BROKEJ:section_name%% markers.
    Supported sections: header, summary, skills, experience, projects,
    open_source, achievements, education.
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
            "skills": self._render_skills(plan.selected_skills),
            "experience": self._render_experience(plan.selected_experiences),
            "projects": self._render_projects(plan.selected_projects),
            "open_source": self._render_open_source(plan.selected_open_source),
            "achievements": self._render_achievements(plan.selected_achievements),
            "education": self._render_education(plan.selected_education),
        }

        def replace(m: re.Match) -> str:
            key = m.group(1)
            if key not in _KNOWN_SECTIONS:
                raise TemplateRenderError(f"Unknown section marker: {key!r}")
            return sections[key]

        return _MARKER_RE.sub(replace, template)

    # ------------------------------------------------------------------ #
    # Section renderers                                                     #
    # ------------------------------------------------------------------ #

    def _render_header(self, detail: dict) -> str:
        name = escape_latex(detail.get("professional_name") or "")
        email = detail.get("email") or ""
        phone = detail.get("phone") or ""
        linkedin = detail.get("linkedin_url") or ""
        github = detail.get("github_url") or ""

        parts: list[str] = []
        if phone:
            parts.append(
                rf"\contactlink{{tel:{_escape_url(phone)}}}{{\faPhone}}{{{escape_latex(phone)}}}"
            )
        if email:
            parts.append(
                rf"\contactlink{{mailto:{_escape_url(email)}}}{{\faEnvelope}}{{{escape_latex(email)}}}"
            )
        if linkedin:
            display = escape_latex(re.sub(r"^https?://", "", linkedin))
            parts.append(rf"\contactlink{{{_escape_url(linkedin)}}}{{\faLinkedin}}{{{display}}}")
        if github:
            parts.append(rf"\href{{{_escape_url(github)}}}{{\textcolor{{accent}}{{\faGithub}}}}")

        contact = r"\hspace{0.8em}".join(parts)
        return (
            rf"\begin{{center}}"
            "\n"
            rf"  {{\LARGE\textbf{{{name}}}}}\\[2pt]"
            "\n"
            rf"  {{\scriptsize"
            "\n"
            f"    {contact}"
            "\n"
            r"  }"
            "\n"
            r"\end{center}"
        )

    def _render_summary(self, summary: str | None) -> str:
        if not summary:
            return ""
        return escape_latex(summary)

    def _render_skills(self, skills: list[SelectedSkill]) -> str:
        groups: dict[str, list[str]] = defaultdict(list)
        for s in skills:
            groups[s.category].append(s.skill_name)

        lines: list[str] = []
        items = list(groups.items())
        for i, (category, names) in enumerate(items):
            label = escape_latex(category.replace("_", " / ").title())
            content = ", ".join(escape_latex(n) for n in names)
            suffix = r" \\" if i < len(items) - 1 else ""
            lines.append(rf"\textbf{{{label}:}} {content}{suffix}")
        return "\n".join(lines)

    def _render_experience(self, entities: list[SelectedEntity]) -> str:
        lines: list[str] = []
        for e in entities:
            m = e.metadata
            role = escape_latex(m.get("role") or "")
            org = escape_latex(m.get("organization") or "")
            location = escape_latex(m.get("location") or "")
            arrangement = escape_latex(m.get("work_arrangement") or "")
            repo_url = _escape_url(m.get("repository_url") or "")
            dates = escape_latex(_fmt_date_range(m.get("start_date"), m.get("end_date")))

            header = rf"\textbf{{{role}}}"
            if repo_url:
                header += rf"\repobar{{{repo_url}}}"
            if dates:
                header += rf"\hfill {dates}"

            sub_parts = [rf"\textit{{{org}}}"]
            if arrangement:
                sub_parts.append(rf"\hfill\textit{{{arrangement}}}")
            if location and not arrangement:
                sub_parts.append(rf"\hfill\textit{{{location}}}")

            lines.append(header + r" \\")
            lines.append("".join(sub_parts))
            if e.statements:
                lines.append(r"\begin{itemize}")
                for stmt in e.statements:
                    lines.append(rf"  \item {escape_latex(stmt)}")
                lines.append(r"\end{itemize}")
        return "\n".join(lines)

    def _render_projects(self, entities: list[SelectedEntity]) -> str:
        lines: list[str] = []
        for e in entities:
            m = e.metadata
            name = escape_latex(m.get("name") or "")
            short_desc = escape_latex(m.get("short_description") or "")
            repo_url = _escape_url(m.get("repository_url") or "")

            header = rf"\textbf{{{name}}}"
            if repo_url:
                header += rf"\repobar{{{repo_url}}}"

            lines.append(header)
            if short_desc:
                lines.append(rf"\textit{{{short_desc}}}")
            if e.statements:
                lines.append(r"\begin{itemize}")
                for stmt in e.statements:
                    lines.append(rf"  \item {escape_latex(stmt)}")
                lines.append(r"\end{itemize}")
        return "\n".join(lines)

    def _render_open_source(self, entities: list[SelectedEntity]) -> str:
        lines: list[str] = []
        for e in entities:
            m = e.metadata
            repo = escape_latex(m.get("repository") or "")
            evidence_url = _escape_url(m.get("evidence_url") or "")
            contribution_type = escape_latex(m.get("contribution_type") or "")

            header = rf"\textbf{{{repo}}}"
            if evidence_url:
                header += (
                    r"\hspace{0.25em}\textbar\hspace{0.3em}"
                    rf"\href{{{evidence_url}}}{{\textcolor{{accent}}{{\faGithub}}}}"
                )
            if contribution_type:
                header += rf"\hfill {contribution_type}"

            lines.append(header)
            if len(e.statements) > 1:
                lines.append(r"\begin{itemize}")
                for stmt in e.statements:
                    lines.append(rf"  \item {escape_latex(stmt)}")
                lines.append(r"\end{itemize}")
            elif len(e.statements) == 1:
                lines.append(escape_latex(e.statements[0]))
        return "\n".join(lines)

    def _render_achievements(self, entities: list[SelectedEntity]) -> str:
        lines: list[str] = []
        for i, e in enumerate(entities):
            m = e.metadata
            name = escape_latex(m.get("name") or "")
            description = m.get("description") or (e.statements[0] if e.statements else "")

            line = rf"\textbf{{{name}}}"
            if description:
                line += f" -- {escape_latex(description)}"
            suffix = r" \\" if i < len(entities) - 1 else ""
            lines.append(line + suffix)
        return "\n".join(lines)

    def _render_education(self, entities: list[SelectedEntity]) -> str:
        lines: list[str] = []
        for e in entities:
            m = e.metadata
            institution = escape_latex(m.get("institution") or "")
            degree = escape_latex(m.get("degree") or "")
            discipline = escape_latex(m.get("discipline") or "")
            location = escape_latex(m.get("location") or "")
            dates = escape_latex(
                _fmt_date_range(
                    m.get("start_date"),
                    m.get("end_date"),
                    bool(m.get("expected_graduation")),
                )
            )

            header = rf"\textbf{{{institution}}}"
            if location:
                header += rf"\hfill {location}"

            degree_line = degree
            if discipline:
                degree_line = f"{degree_line} in {discipline}" if degree_line else discipline
            if dates:
                degree_line += rf"\hfill {dates}"

            lines.append(header + r" \\")
            if degree_line:
                lines.append(degree_line)
        return "\n".join(lines)
