"""Shared helpers for application-packet tests."""

from __future__ import annotations

from cairn.database.models import Candidate, Job, new_id, utcnow
from cairn.runtime import Runtime


def seed_candidate_only(runtime: Runtime, candidate_id: str = "candidate") -> str:
    """Insert a bare Candidate row with no profile version."""
    with runtime.factory.begin() as session:
        if not session.get(Candidate, candidate_id):
            session.add(Candidate(id=candidate_id))
    return candidate_id


def seed_job(runtime: Runtime, *, title: str = "Software Engineer", company: str = "Acme") -> str:
    job_id = new_id()
    with runtime.factory.begin() as session:
        job = Job(
            id=job_id,
            title=title,
            normalized_title=title.lower(),
            company_name=company,
            normalized_company=company.lower(),
            description_text="",
            listing_url=f"https://example.com/jobs/{job_id}",
            first_seen_at=utcnow(),
            last_seen_at=utcnow(),
        )
        session.add(job)
    return job_id
