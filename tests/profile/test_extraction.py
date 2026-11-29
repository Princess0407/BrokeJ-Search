from pathlib import Path

import pytest

from cairn.core.exceptions import InvalidDocumentError
from cairn.profile.extraction import PdfDocumentExtractor
from cairn.profile.parser import DeterministicResumeParser


def test_pdf_extraction_and_sections(resume_path: Path) -> None:
    document = PdfDocumentExtractor().extract(resume_path)
    profile = DeterministicResumeParser().parse(document)
    assert document.page_count == 1
    assert len(document.links) > 0
    assert {entity.entity_type for entity in profile.entities} == {
        "experience",
        "project",
        "education",
        "contribution",
        "achievement",
    }
    assert len([e for e in profile.entities if e.entity_type == "project"]) == 2
    # Email must not appear as a plain-text value inside any issue dict (privacy boundary).
    assert all(profile.email not in issue.values() for issue in profile.issues if profile.email)


def test_resume_a_entity_counts(resume_path: Path) -> None:
    document = PdfDocumentExtractor().extract(resume_path)
    profile = DeterministicResumeParser().parse(document)
    types = [e.entity_type for e in profile.entities]
    assert types.count("experience") == 2
    assert types.count("project") == 2
    assert types.count("contribution") == 3
    assert types.count("achievement") == 2
    assert types.count("education") == 1


def test_resume_a_skills_extracted(resume_path: Path) -> None:
    document = PdfDocumentExtractor().extract(resume_path)
    profile = DeterministicResumeParser().parse(document)
    names = {s.canonical_name for s in profile.skills}
    assert "Python" in names
    assert "Git" in names
    assert len(profile.skills) >= 20


def test_resume_a_github_url_is_profile_link(resume_path: Path) -> None:
    document = PdfDocumentExtractor().extract(resume_path)
    profile = DeterministicResumeParser().parse(document)
    assert profile.github_url is not None
    # Profile link has only one path component (not a repo or PR link).
    from urllib.parse import urlsplit

    components = [p for p in urlsplit(profile.github_url).path.strip("/").split("/") if p]
    assert len(components) == 1


def test_resume_a_experience_dates_extracted(resume_path: Path) -> None:
    document = PdfDocumentExtractor().extract(resume_path)
    profile = DeterministicResumeParser().parse(document)
    experiences = [e for e in profile.entities if e.entity_type == "experience"]
    # At least one experience should have a start date extracted from the PDF.
    assert any(e.data.get("start_date") is not None for e in experiences)


def test_resume_a_contributions_have_pr_references(resume_path: Path) -> None:
    document = PdfDocumentExtractor().extract(resume_path)
    profile = DeterministicResumeParser().parse(document)
    contribs = [e for e in profile.entities if e.entity_type == "contribution"]
    pr_refs = [c for c in contribs if c.data.get("reference")]
    assert len(pr_refs) >= 2


def test_resume_b_alternate_section_headings(resume_path_b: Path) -> None:
    document = PdfDocumentExtractor().extract(resume_path_b)
    profile = DeterministicResumeParser().parse(document)
    # Resume B uses WORK EXPERIENCE and TECHNICAL SKILLS headings.
    assert "experience" in profile.sections
    assert "skills" in profile.sections
    assert "education" in profile.sections


def test_resume_b_education_first_in_sections(resume_path_b: Path) -> None:
    # Education appears before experience in resume B; parser must handle any order.
    document = PdfDocumentExtractor().extract(resume_path_b)
    profile = DeterministicResumeParser().parse(document)
    edu = [e for e in profile.entities if e.entity_type == "education"]
    exp = [e for e in profile.entities if e.entity_type == "experience"]
    assert len(edu) == 1
    assert len(exp) == 2


def test_resume_b_entity_types(resume_path_b: Path) -> None:
    document = PdfDocumentExtractor().extract(resume_path_b)
    profile = DeterministicResumeParser().parse(document)
    types = {e.entity_type for e in profile.entities}
    assert "education" in types
    assert "experience" in types
    assert "project" in types
    assert "achievement" in types
    # Resume B has no open-source section.
    assert "contribution" not in types


def test_resume_b_project_repo_urls_extracted(resume_path_b: Path) -> None:
    document = PdfDocumentExtractor().extract(resume_path_b)
    profile = DeterministicResumeParser().parse(document)
    projects = [e for e in profile.entities if e.entity_type == "project"]
    with_url = [p for p in projects if p.data.get("repository_url")]
    assert len(with_url) >= 2


def test_invalid_pdf_is_rejected(tmp_path: Path) -> None:
    source = tmp_path / "not.pdf"
    source.write_text("not a pdf")
    with pytest.raises(InvalidDocumentError):
        PdfDocumentExtractor().extract(source)
