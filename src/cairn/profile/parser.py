from __future__ import annotations

import re
from typing import Protocol
from urllib.parse import urlsplit

from cairn.profile.normalization import normalize_key, normalize_skill
from cairn.profile.schemas import (
    ExtractedDocument,
    ParsedEntity,
    ParsedProfile,
    ParsedSkill,
)

# Maps lower-cased heading aliases to canonical section names.
SECTION_ALIASES: dict[str, str] = {
    "professional summary": "summary",
    "summary": "summary",
    "objective": "summary",
    "profile": "summary",
    "core competencies": "skills",
    "competencies": "skills",
    "skills": "skills",
    "technical skills": "skills",
    "key skills": "skills",
    "professional experience": "experience",
    "experience": "experience",
    "work experience": "experience",
    "employment history": "experience",
    "projects": "projects",
    "open source contributions": "open_source",
    "open source": "open_source",
    "contributions": "open_source",
    "achievements": "achievements",
    "awards": "achievements",
    "honors": "achievements",
    "honours": "achievements",
    "education": "education",
    "academic background": "education",
}

_DATE_RANGE_RE = re.compile(r"([A-Z][a-z]{2}\s+\d{4})\s*[-–]\s*([A-Z][a-z]{2}\s+\d{4}|Present)")
_REPO_HEADER_RE = re.compile(r"^[\w.-]+/[\w.-]+")
_MONTH_MAP: dict[str, str] = {
    "jan": "01",
    "feb": "02",
    "mar": "03",
    "apr": "04",
    "may": "05",
    "jun": "06",
    "jul": "07",
    "aug": "08",
    "sep": "09",
    "oct": "10",
    "nov": "11",
    "dec": "12",
}


class ResumeParser(Protocol):
    name: str
    version: str

    def parse(self, document: ExtractedDocument) -> ParsedProfile: ...


def _clean_text(text: str) -> str:
    # Generic OCR artefacts: common letter-space splits from PDF extraction
    ocr_fixes = {
        "SUMMAR Y": "SUMMARY",
        "EDUCA TION": "EDUCATION",
        "F rameworks": "Frameworks",
        "T ools": "Tools",
        "T echnology": "Technology",
    }
    for old, new in ocr_fixes.items():
        text = text.replace(old, new)
    return text.replace(" ", " ").replace("\r", "")


def _detect_sections(text: str) -> dict[str, str]:
    """Find section headings by alias and return canonical-name → body text."""
    # Collect every heading occurrence to use all positions as section boundaries.
    all_positions: list[tuple[int, str]] = []
    for alias, canonical in SECTION_ALIASES.items():
        m = re.search(rf"(?im)^\s*{re.escape(alias)}\s*$", text)
        if m:
            all_positions.append((m.start(), canonical))
    all_positions.sort()
    seen: set[str] = set()
    result: dict[str, str] = {}
    for i, (pos, canonical) in enumerate(all_positions):
        body_start = text.find("\n", pos) + 1
        body_end = all_positions[i + 1][0] if i + 1 < len(all_positions) else len(text)
        if canonical not in seen:
            seen.add(canonical)
            result[canonical] = text[body_start:body_end].strip()
    return result


def _matching_link(links: list[str], *needles: str) -> str | None:
    for link in links:
        lower = link.casefold()
        if all(needle.casefold() in lower for needle in needles):
            return link
    return None


def _github_profile(links: list[str]) -> str | None:
    """Return first github.com link that looks like a user profile (single path component)."""
    for link in links:
        parts = urlsplit(link)
        if "github.com" in parts.netloc:
            components = [p for p in parts.path.strip("/").split("/") if p]
            if len(components) == 1:
                return link
    return None


def _parse_month_year(text: str) -> str | None:
    m = re.match(r"([A-Z][a-z]{2})\s+(\d{4})", text.strip())
    if not m:
        return None
    month = _MONTH_MAP.get(m.group(1).lower())
    return f"{m.group(2)}-{month}-01" if month else None


def _group_blocks(text: str, is_header_fn: object) -> list[tuple[str, list[str], list[str]]]:
    """
    Group section lines into (header, extra_lines, bullets) blocks.
    A new block starts when is_header_fn(line) returns true.
    """
    blocks: list[tuple[str, list[str], list[str]]] = []
    header = ""
    extras: list[str] = []
    bullets: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("•"):
            bullet = re.sub(r"\s+", " ", line[1:]).strip()
            if bullet:
                bullets.append(bullet)
        elif is_header_fn(line):  # type: ignore[operator]
            if header:
                blocks.append((header, extras, bullets))
            header = line
            extras = []
            bullets = []
        else:
            extras.append(line)
    if header:
        blocks.append((header, extras, bullets))
    return blocks


def _parse_experience_section(section: str, links: list[str]) -> list[ParsedEntity]:
    entities: list[ParsedEntity] = []
    blocks = _group_blocks(section, lambda line: "|" in line)
    for header, extras, all_bullets in blocks:
        parts = [p.strip() for p in header.split("|")]
        if len(parts) < 2:
            continue
        org, role = parts[0], parts[1]
        location = parts[2] if len(parts) > 2 else None

        start_date = end_date = None
        for extra in extras:
            dm = _DATE_RANGE_RE.search(extra)
            if dm:
                start_date = _parse_month_year(dm.group(1))
                end_date = None if dm.group(2) == "Present" else _parse_month_year(dm.group(2))
                break

        tech_line = next((b for b in all_bullets if b.casefold().startswith("stack:")), "")
        technologies = (
            [v.strip() for v in tech_line.split(":", 1)[-1].split(",") if v.strip()]
            if tech_line
            else []
        )
        statements = [b for b in all_bullets if b != tech_line]

        work_arrangement: str | None = None
        if location:
            loc_lower = location.lower()
            if "remote" in loc_lower:
                work_arrangement = "remote"
            elif "hybrid" in loc_lower:
                work_arrangement = "hybrid"
            elif "on-site" in loc_lower or "onsite" in loc_lower:
                work_arrangement = "on_site"

        employment_type: str | None = None
        if any(kw in role.lower() for kw in ("intern", "co-op", "coop")):
            employment_type = "internship"

        year = start_date[:4] if start_date else "unknown"
        identity_key = f"{normalize_key(org)}-{normalize_key(role)}-{year}"

        entities.append(
            ParsedEntity(
                entity_type="experience",
                identity_key=identity_key,
                title=role,
                section="experience",
                data={
                    "organization": org,
                    "role": role,
                    "location": location,
                    "work_arrangement": work_arrangement,
                    "start_date": start_date,
                    "end_date": end_date,
                    "employment_type": employment_type,
                },
                statements=statements,
                technologies=technologies,
                source_url=None,
            )
        )
    return entities


def _parse_projects_section(section: str, links: list[str]) -> list[ParsedEntity]:
    entities: list[ParsedEntity] = []
    blocks = _group_blocks(section, lambda line: "|" in line)
    for header, _extras, bullets in blocks:
        parts = [p.strip() for p in header.split("|", 1)]
        name = parts[0].rstrip(":").strip()
        if not name:
            continue
        tech_str = parts[1] if len(parts) > 1 else ""
        technologies = [v.strip() for v in tech_str.split(",") if v.strip()]
        short_desc = bullets[0] if bullets else None

        name_key = normalize_key(name)
        repo_url = _matching_link(links, f"/{name_key}") or _matching_link(
            links, f"/{name.lower()}"
        )
        repo_path = urlsplit(repo_url).path.strip("/") if repo_url else None
        identity_key = f"project-{normalize_key(repo_path or name)}"

        entities.append(
            ParsedEntity(
                entity_type="project",
                identity_key=identity_key,
                title=name,
                section="projects",
                data={
                    "name": name,
                    "short_description": short_desc,
                    "repository_url": repo_url,
                },
                statements=bullets,
                technologies=technologies,
                source_url=repo_url,
            )
        )
    return entities


def _parse_open_source_section(section: str, links: list[str]) -> list[ParsedEntity]:
    entities: list[ParsedEntity] = []
    blocks = _group_blocks(section, lambda line: bool(_REPO_HEADER_RE.match(line)))
    for header, _extras, bullets in blocks:
        repo = header.split("|")[0].strip()
        if not repo:
            continue
        for statement in bullets:
            ref_m = re.search(r"PR\s*#(\d+)", statement)
            ref = f"PR #{ref_m.group(1)}" if ref_m else None
            status = "merged" if "merged" in statement.lower() else "unknown"
            url = _matching_link(links, repo.lower(), ref_m.group(1)) if ref_m else None
            identity_key = f"contrib-{normalize_key(repo)}-{normalize_key(ref or statement[:30])}"
            entities.append(
                ParsedEntity(
                    entity_type="contribution",
                    identity_key=identity_key,
                    title=f"{repo} {ref or 'contribution'}",
                    section="open_source",
                    data={
                        "repository": repo,
                        "reference": ref,
                        "contribution_type": "pull_request",
                        "status": status,
                        "evidence_url": url,
                    },
                    statements=[statement],
                    technologies=[],
                    source_url=url,
                )
            )
    return entities


def _parse_achievements_section(section: str) -> list[ParsedEntity]:
    entities: list[ParsedEntity] = []
    full_text = re.sub(r"\s*\n\s*", " ", section).strip()
    for line in section.splitlines():
        line = line.strip()
        if not line or line.startswith("•"):
            continue
        name_part = line.split(" - ", 1)[0].strip()
        year_m = re.search(r"\b(\d{4})\b", name_part)
        year = int(year_m.group(1)) if year_m else None
        entities.append(
            ParsedEntity(
                entity_type="achievement",
                identity_key=f"achievement-{normalize_key(name_part)}",
                title=name_part,
                section="achievements",
                data={"name": name_part, "achieved_year": year, "description": full_text},
            )
        )
    return entities


def _parse_education_section(section: str) -> list[ParsedEntity]:
    lines = [ln.strip() for ln in section.splitlines() if ln.strip()]
    if not lines:
        return []
    inst_parts = [p.strip() for p in lines[0].split("|")]
    institution = inst_parts[0]
    degree = inst_parts[1] if len(inst_parts) > 1 else None
    discipline = inst_parts[2] if len(inst_parts) > 2 else None

    location = start_date = end_date = None
    expected = False
    for line in lines[1:]:
        if "|" in line:
            loc_parts = [p.strip() for p in line.split("|")]
            location = loc_parts[0]
            for part in loc_parts[1:]:
                dm = _DATE_RANGE_RE.search(part)
                if dm:
                    start_date = _parse_month_year(dm.group(1))
                    end_date = None if dm.group(2) == "Present" else _parse_month_year(dm.group(2))
                    expected = "Expected" in part
                    break
        else:
            dm = _DATE_RANGE_RE.search(line)
            if dm:
                start_date = _parse_month_year(dm.group(1))
                end_date = None if dm.group(2) == "Present" else _parse_month_year(dm.group(2))
                expected = "Expected" in line

    year_key = start_date[:4] if start_date else "unknown"
    return [
        ParsedEntity(
            entity_type="education",
            identity_key=f"{normalize_key(institution)}-{year_key}",
            title=degree or institution,
            section="education",
            data={
                "institution": institution,
                "degree": degree,
                "discipline": discipline,
                "location": location,
                "start_date": start_date,
                "end_date": end_date,
                "expected_graduation": expected,
            },
        )
    ]


class DeterministicResumeParser:
    name = "deterministic_resume"
    version = "2"

    def parse(self, document: ExtractedDocument) -> ParsedProfile:
        text = _clean_text(document.text)
        sections = _detect_sections(text)
        links = [link.url for link in document.links]
        lines = [line.strip() for line in text.splitlines() if line.strip()]

        profile = ParsedProfile(sections=sections)
        profile.name = lines[0] if lines and not lines[0].isupper() else None
        profile.email = next(iter(re.findall(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", text)), None)
        profile.phone = next(iter(re.findall(r"\+?\d[\d ]{8,}\d", text)), None)
        profile.linkedin_url = _matching_link(links, "linkedin.com")
        profile.github_url = _github_profile(links)
        profile.summary = re.sub(r"\s*\n\s*", " ", sections.get("summary", "")) or None

        skills: dict[str, ParsedSkill] = {}
        for line in sections.get("skills", "").splitlines():
            if ":" not in line:
                continue
            label, values = line.split(":", 1)
            for value in values.split(","):
                canonical, category = normalize_skill(value)
                if canonical:
                    skills[canonical.casefold()] = ParsedSkill(
                        canonical_name=canonical,
                        category=category if category != "other" else normalize_key(label),
                        original=value.strip(),
                    )

        entities: list[ParsedEntity] = []
        entities.extend(_parse_experience_section(sections.get("experience", ""), links))
        entities.extend(_parse_projects_section(sections.get("projects", ""), links))
        entities.extend(_parse_open_source_section(sections.get("open_source", ""), links))
        entities.extend(_parse_achievements_section(sections.get("achievements", "")))
        entities.extend(_parse_education_section(sections.get("education", "")))
        profile.entities = entities

        for entity in entities:
            for technology in entity.technologies:
                canonical, category = normalize_skill(technology)
                skills.setdefault(
                    canonical.casefold(),
                    ParsedSkill(canonical_name=canonical, category=category, original=technology),
                )
        profile.skills = sorted(skills.values(), key=lambda s: s.canonical_name.casefold())

        if not profile.entities:
            profile.issues.append({"code": "no_entities", "severity": "error"})
        return profile
