"""Bounded concurrency: identify() must not create duplicate applications
when raced from multiple threads against the same on-disk SQLite database."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from cairn.runtime import Runtime

from .helpers import seed_candidate_only, seed_job


def test_concurrent_identify_does_not_duplicate_application(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    job_id = seed_job(runtime)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(
            pool.map(lambda _: runtime.applications.identify("candidate", job_id), range(8))
        )

    ids = {r.application_id for r in results}
    assert len(ids) == 1

    all_apps = runtime.applications.list_for_candidate("candidate")
    assert len(all_apps) == 1
