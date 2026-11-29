"""Unit tests for the generic DeterministicResumeParser."""

from __future__ import annotations

from pathlib import Path

from cairn.profile.parser import (
    DeterministicResumeParser,
    _detect_sections,
    _parse_achievements_section,
    _parse_education_section,
    _parse_experience_section,
    _parse_open_source_section,
    _parse_projects_section,
)
from cairn.profile.schemas import ExtractedDocument, ExtractedLink


def _doc(text: str, links: list[str] | None = None) -> ExtractedDocument:
    import hashlib

    raw = text.encode()
    return ExtractedDocument(
        text=text,
        pages=[text],
        links=[ExtractedLink(url=u, page_number=1) for u in (links or [])],
        page_count=1,
        sha256=hashlib.sha256(raw).hexdigest(),
        byte_size=len(raw),
    )


# ---------------------------------------------------------------------------
# Section detection
# ---------------------------------------------------------------------------


def test_detect_standard_headings() -> None:
    text = "PROFESSIONAL EXPERIENCE\nfoo\nPROJECTS\nbar"
    sections = _detect_sections(text)
    assert "experience" in sections
    assert "projects" in sections


def test_detect_alias_headings() -> None:
    text = "WORK EXPERIENCE\nfoo\nTECHNICAL SKILLS\nbar"
    sections = _detect_sections(text)
    assert sections.get("experience") == "foo"
    assert sections.get("skills") == "bar"


def test_detect_case_insensitive() -> None:
    text = "Education\nSpringfield University\nProjects\nmy-proj"
    sections = _detect_sections(text)
    assert "education" in sections
    assert "projects" in sections


def test_detect_deduplicates_canonical() -> None:
    # Both "work experience" and "professional experience" map to "experience".
    # Only the first occurrence should be kept.
    text = "WORK EXPERIENCE\nfoo\nPROFESSIONAL EXPERIENCE\nbar"
    sections = _detect_sections(text)
    assert sections["experience"] == "foo"


# ---------------------------------------------------------------------------
# Experience parsing
# ---------------------------------------------------------------------------


def test_experience_org_and_role_extracted() -> None:
    section = "Acme Corp | Software Engineer | Remote\nMay 2024 - Aug 2024\n• Built APIs."
    entities = _parse_experience_section(section, [])
    assert len(entities) == 1
    assert entities[0].data["organization"] == "Acme Corp"
    assert entities[0].data["role"] == "Software Engineer"
    assert entities[0].data["work_arrangement"] == "remote"


def test_experience_dates_extracted() -> None:
    section = "Beta Inc | Analyst | On-site\nJan 2023 - Dec 2023\n• Did analysis."
    entities = _parse_experience_section(section, [])
    assert entities[0].data["start_date"] == "2023-01-01"
    assert entities[0].data["end_date"] == "2023-12-01"


def test_experience_intern_employment_type() -> None:
    section = "StartupX | Backend Intern | Remote\nJun 2025 - Aug 2025\n• Did work."
    entities = _parse_experience_section(section, [])
    assert entities[0].data["employment_type"] == "internship"


def test_experience_tech_stack_extracted_as_technologies() -> None:
    section = "Corp | Dev | Remote\nJan 2024 - May 2024\n• Stack: Python, Docker\n• Did things."
    entities = _parse_experience_section(section, [])
    assert "Python" in entities[0].technologies
    assert "Docker" in entities[0].technologies


def test_experience_stack_line_not_in_statements() -> None:
    section = "Corp | Dev | Remote\nJan 2024 - May 2024\n• Stack: Python\n• Built a system."
    entities = _parse_experience_section(section, [])
    assert not any(s.lower().startswith("stack:") for s in entities[0].statements)


def test_experience_multiple_entries() -> None:
    section = (
        "Alpha | Eng | Remote\nJan 2024 - Jun 2024\n• Work.\n"
        "Beta | Dev | On-site\nJul 2024 - Dec 2024\n• More work."
    )
    entities = _parse_experience_section(section, [])
    assert len(entities) == 2
    assert entities[0].data["organization"] == "Alpha"
    assert entities[1].data["organization"] == "Beta"


def test_experience_identity_key_uses_org_role_year() -> None:
    section = "FictionalCorp | ML Intern | Remote\nMay 2026 - Aug 2026\n• Did ML."
    entities = _parse_experience_section(section, [])
    key = entities[0].identity_key
    assert "fictionalcorp" in key
    assert "ml-intern" in key
    assert "2026" in key


def test_experience_identity_key_deterministic() -> None:
    section = "FictionalCorp | ML Intern | Remote\nMay 2026 - Aug 2026\n• Did ML."
    key_a = _parse_experience_section(section, [])[0].identity_key
    key_b = _parse_experience_section(section, [])[0].identity_key
    assert key_a == key_b


def test_experience_unknown_org_still_extracted() -> None:
    # Parser must not require a known employer name.
    section = "UnknownOrg2099 | Researcher | Remote\nJan 2029 - Jun 2029\n• New research."
    entities = _parse_experience_section(section, [])
    assert len(entities) == 1
    assert entities[0].data["organization"] == "UnknownOrg2099"


# ---------------------------------------------------------------------------
# Projects parsing
# ---------------------------------------------------------------------------


def test_project_name_and_tech_extracted() -> None:
    section = "myproject | Python, FastAPI\n• Built a thing."
    entities = _parse_projects_section(section, [])
    assert entities[0].data["name"] == "myproject"
    assert "Python" in entities[0].technologies
    assert "FastAPI" in entities[0].technologies


def test_project_trailing_colon_stripped() -> None:
    section = "my-proj: | C, CMake\n• Firmware library."
    entities = _parse_projects_section(section, [])
    assert entities[0].data["name"] == "my-proj"


def test_project_repo_url_matched_from_links() -> None:
    links = ["https://github.com/user/myproject"]
    section = "myproject | Python\n• Useful tool."
    entities = _parse_projects_section(section, links)
    assert entities[0].data["repository_url"] == "https://github.com/user/myproject"


def test_project_unknown_name_still_extracted() -> None:
    # Parser must extract any project name, not just known ones.
    section = "xyzzy-9000 | Rust, WASM\n• A novel tool."
    entities = _parse_projects_section(section, [])
    assert len(entities) == 1
    assert entities[0].data["name"] == "xyzzy-9000"


def test_project_identity_key_uses_repo_path_when_available() -> None:
    links = ["https://github.com/someuser/xyzzy-9000"]
    section = "xyzzy-9000 | Rust\n• Tool."
    entities = _parse_projects_section(section, links)
    assert "someuser-xyzzy-9000" in entities[0].identity_key


def test_project_multiple_entries() -> None:
    section = "proj-a | Python\n• A.\nproj-b | Go\n• B."
    entities = _parse_projects_section(section, [])
    assert len(entities) == 2


# ---------------------------------------------------------------------------
# Open source parsing
# ---------------------------------------------------------------------------


def test_open_source_repo_and_pr_extracted() -> None:
    links = ["https://github.com/owner/repo/pull/42"]
    section = "owner/repo | A library\n• Fixed a bug, PR #42, merged."
    entities = _parse_open_source_section(section, links)
    assert len(entities) == 1
    assert entities[0].data["repository"] == "owner/repo"
    assert entities[0].data["reference"] == "PR #42"
    assert entities[0].data["status"] == "merged"
    assert entities[0].data["evidence_url"] == "https://github.com/owner/repo/pull/42"


def test_open_source_multiple_prs_per_repo() -> None:
    section = "owner/repo | A lib\n• Added feature, PR #10, merged.\n• Fixed bug, PR #8, merged."
    entities = _parse_open_source_section(section, [])
    assert len(entities) == 2
    refs = {e.data["reference"] for e in entities}
    assert refs == {"PR #10", "PR #8"}


def test_open_source_multiple_repos() -> None:
    section = "org/lib-a | Python\n• PR #1 fix.\norg/lib-b | JS\n• PR #2 feature."
    entities = _parse_open_source_section(section, [])
    repos = {e.data["repository"] for e in entities}
    assert repos == {"org/lib-a", "org/lib-b"}


def test_open_source_unknown_repo_still_supported() -> None:
    section = "randomuser/unknownrepo | Some lib\n• Added docs, PR #3."
    entities = _parse_open_source_section(section, [])
    assert len(entities) == 1
    assert entities[0].data["repository"] == "randomuser/unknownrepo"


def test_open_source_absent_section_no_entities() -> None:
    entities = _parse_open_source_section("", [])
    assert entities == []


# ---------------------------------------------------------------------------
# Achievements parsing
# ---------------------------------------------------------------------------


def test_achievement_name_and_year_extracted() -> None:
    section = "FooBar Scholar 2025 - Selected from 400 applicants."
    entities = _parse_achievements_section(section)
    assert len(entities) == 1
    assert entities[0].data["achieved_year"] == 2025
    assert "FooBar Scholar" in entities[0].title


def test_achievement_multiple_lines() -> None:
    section = "Award A 2024 - First prize.\nAward B 2023 - Runner up."
    entities = _parse_achievements_section(section)
    assert len(entities) == 2


def test_achievement_absent_section_no_entities() -> None:
    assert _parse_achievements_section("") == []


# ---------------------------------------------------------------------------
# Education parsing
# ---------------------------------------------------------------------------


def test_education_institution_and_degree() -> None:
    section = "Fictional University | BSc Computer Science\nCityville, ZZ | Sep 2021 - May 2025"
    entities = _parse_education_section(section)
    assert len(entities) == 1
    assert entities[0].data["institution"] == "Fictional University"
    assert entities[0].data["degree"] == "BSc Computer Science"
    assert entities[0].data["location"] == "Cityville, ZZ"
    assert entities[0].data["start_date"] == "2021-09-01"
    assert entities[0].data["end_date"] == "2025-05-01"


def test_education_expected_graduation_flag() -> None:
    section = "Uni X | BE Engineering\nCity, YY | Sep 2022 - May 2026 (Expected)"
    entities = _parse_education_section(section)
    assert entities[0].data["expected_graduation"] is True


def test_education_absent_section_no_entities() -> None:
    assert _parse_education_section("") == []


# ---------------------------------------------------------------------------
# Full parser integration (no PDF, text-only)
# ---------------------------------------------------------------------------


def test_parser_all_sections_round_trip() -> None:
    text = (
        "Jane Dev\njane@example.com | +1 555 300 4000\n\n"
        "PROFESSIONAL SUMMARY\nExperienced developer.\n\n"
        "CORE COMPETENCIES\nLanguages: Python, SQL\nTools: Git, Docker\n\n"
        "PROFESSIONAL EXPERIENCE\n"
        "MegaCorp | Senior Dev | Remote\nJan 2023 - Present\n"
        "• Stack: Python\n• Led backend team.\n\n"
        "PROJECTS\n"
        "cool-tool | Python, FastAPI\n• A useful tool.\n\n"
        "OPEN SOURCE CONTRIBUTIONS\n"
        "some-org/some-repo | Python lib\n• Added retry logic, PR #7, merged.\n\n"
        "ACHIEVEMENTS\nBest Developer 2024 - Recognised by peers.\n\n"
        "EDUCATION\nState University | BSc CS\nCapital, ST | Sep 2019 - May 2023\n"
    )
    profile = DeterministicResumeParser().parse(_doc(text))
    assert profile.name == "Jane Dev"
    assert profile.email == "jane@example.com"
    types = {e.entity_type for e in profile.entities}
    assert types == {"experience", "project", "contribution", "achievement", "education"}
    assert len(profile.skills) >= 4


def test_parser_no_entities_issue_raised() -> None:
    text = "Nobody\nnobody@example.com\n\nPROFESSIONAL SUMMARY\nNothing here.\n"
    profile = DeterministicResumeParser().parse(_doc(text))
    codes = {issue["code"] for issue in profile.issues}
    assert "no_entities" in codes


def test_parser_duplicate_entity_identity_keys_handled() -> None:
    # Two experience entries with the same org/role/year produce identical keys.
    # The service deduplicates; the parser itself just produces both.
    text = (
        "X\nx@example.com\n\n"
        "PROFESSIONAL EXPERIENCE\n"
        "Acme | Dev | Remote\nJan 2024 - Jun 2024\n• Did work.\n"
        "Acme | Dev | Remote\nJan 2024 - Jun 2024\n• Did same work again.\n"
    )
    profile = DeterministicResumeParser().parse(_doc(text))
    keys = [e.identity_key for e in profile.entities if e.entity_type == "experience"]
    assert len(keys) == 2
    # Keys are identical — duplicates for the service to deduplicate.
    assert keys[0] == keys[1]


# ---------------------------------------------------------------------------
# Privacy / audit
# ---------------------------------------------------------------------------


def test_parser_source_contains_no_candidate_specific_facts() -> None:
    """Fail if the production parser still references known candidate-specific strings."""
    parser_src = Path(__file__).parents[2] / "src" / "cairn" / "profile" / "parser.py"
    text = parser_src.read_text()
    forbidden = [
        "Princess0407",
        "aayushch",
        "ra3xdh",
        "qucs",
        "provtrack",
        "GXU-1",
        "FOSSEE",
        "IIT Bombay",
        "Acharya",
        "HP AIR",
        "HPAIR",
        "Microsoft Codess",
        "ICELang",
        "laya",
    ]
    found = [s for s in forbidden if s in text]
    assert found == [], f"Candidate-specific strings still present in parser.py: {found}"
