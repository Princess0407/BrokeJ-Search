"""Shared helpers for tailoring tests."""

from __future__ import annotations

from pathlib import Path

from brokej_search.database.models import Job, new_id, utcnow
from brokej_search.runtime import Runtime


def seed_candidate(runtime: Runtime, resume_path: Path, candidate_id: str = "candidate") -> str:
    """Ingest resume and return profile_version_id."""
    runtime.profiles.ingest_resume(candidate_id, resume_path)
    with runtime.factory() as session:
        from brokej_search.database.models import Candidate

        c = session.get(Candidate, candidate_id)
        return c.current_profile_version_id  # type: ignore[return-value]


def seed_job(
    runtime: Runtime,
    *,
    title: str = "Software Engineer",
    company: str = "Acme",
    description: str = "",
    required_skills: list[str] | None = None,
    preferred_skills: list[str] | None = None,
) -> str:
    """Insert a minimal Job row and return its id."""
    job_id = new_id()
    with runtime.factory.begin() as session:
        job = Job(
            id=job_id,
            title=title,
            normalized_title=title.lower(),
            company_name=company,
            normalized_company=company.lower(),
            description_text=description,
            listing_url=f"https://example.com/jobs/{job_id}",
            required_skills=required_skills or [],
            preferred_skills=preferred_skills or [],
            first_seen_at=utcnow(),
            last_seen_at=utcnow(),
        )
        session.add(job)
    return job_id
