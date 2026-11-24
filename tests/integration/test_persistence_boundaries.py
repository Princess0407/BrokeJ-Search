"""
Focused tests for P2 persistence boundary requirements:

- SessionFactory Protocol is structurally satisfied by the runtime-provided sessionmaker.
- ProfileService and DiscoveryService accept SessionFactory, not sessionmaker specifically.
- Transactions roll back correctly on failure (no partial commits).
- CLI and API remain free of direct ORM imports.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select

from cairn.database import SessionFactory
from cairn.database.models import Candidate

SRC = Path(__file__).resolve().parents[2] / "src"


# --- Protocol structural tests ---


def test_session_factory_protocol_is_satisfied_by_sessionmaker(runtime: Any) -> None:
    """The runtime-provided sessionmaker satisfies SessionFactory without subclassing."""
    factory = runtime.factory
    assert isinstance(factory, SessionFactory)  # type: ignore[arg-type]


def test_profile_service_constructor_accepts_session_factory_protocol(runtime: Any) -> None:
    """ProfileService can be constructed with the Protocol type, not sessionmaker specifically."""
    from cairn.profile.service import ProfileService

    # ProfileService already holds a SessionFactory in runtime; verify it works
    assert isinstance(runtime.profiles, ProfileService)
    # The factory stored is the same sessionmaker that satisfies the Protocol
    factory: SessionFactory = runtime.factory
    ps = ProfileService(factory, runtime.settings)
    assert ps is not None


def test_discovery_service_constructor_accepts_session_factory_protocol(runtime: Any) -> None:
    from cairn.discovery.service import DiscoveryService

    factory: SessionFactory = runtime.factory
    ds = DiscoveryService(factory, runtime.settings)
    assert ds is not None


# --- Transaction rollback tests ---


def test_profile_service_rolls_back_on_extractor_failure(runtime: Any, tmp_path: Path) -> None:
    """If the extractor raises, no Candidate row should be committed."""
    bad_pdf = tmp_path / "bad.pdf"
    bad_pdf.write_bytes(b"not a pdf")

    from cairn.core.exceptions import InvalidDocumentError

    with pytest.raises(InvalidDocumentError):
        runtime.profiles.ingest_resume("candidate-rollback", bad_pdf)

    with runtime.factory() as session:
        count = session.scalar(
            select(func.count(Candidate.id)).where(Candidate.id == "candidate-rollback")
        )
    assert count == 0


def test_discovery_rollback_records_failure_without_partial_jobs(
    runtime: Any,
) -> None:
    """
    When a connector raises, _run_source writes a 'failed' SourceRun but no Job rows
    for that source. The discovery service must not leave partial job state.
    """
    import asyncio

    import httpx

    from cairn.connectors.base import JobConnector
    from cairn.database.models import Job, SourceRun
    from cairn.discovery.schemas import SourceCreate

    source_id = runtime.discovery.add_source(
        SourceCreate(
            name="failing-source",
            connector_type="greenhouse",
            board_identifier="test-board",
            company_name="Acme",
        )
    )

    class FailingConnector(JobConnector):
        connector_type = "greenhouse"

        async def fetch(self, checkpoint=None):  # type: ignore[override]
            raise RuntimeError("connector always fails")
            yield  # type: ignore[misc]

    asyncio.run(
        runtime.discovery.run(
            [source_id],
            connector_overrides={source_id: FailingConnector(httpx.AsyncClient(), "", "")},
        )
    )

    with runtime.factory() as session:
        job_count = session.scalar(select(func.count(Job.id)).where(Job.company_name == "Acme"))
        source_run = session.scalar(select(SourceRun).where(SourceRun.source_id == source_id))

    assert job_count == 0, "No jobs should be committed for a fully failing source"
    assert source_run is not None
    assert source_run.status == "failed"


# --- Import boundary: CLI and API must not use ORM directly ---


def _cairn_imports(package_path: Path) -> list[tuple[str, str]]:
    """Return (file, full_import) for all imports in a file."""
    result: list[tuple[str, str]] = []
    tree = ast.parse(package_path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                result.append((package_path.name, alias.name))
        elif isinstance(node, ast.ImportFrom) and node.module:
            result.append((package_path.name, node.module))
    return result


def test_cli_has_no_direct_orm_imports() -> None:
    for _, module in _cairn_imports(SRC / "cairn" / "cli.py"):
        assert not module.startswith("sqlalchemy"), (
            f"cli.py must not import sqlalchemy directly: {module}"
        )


def test_api_has_no_orm_query_imports() -> None:
    """
    api.py may use sqlalchemy.text for the /readyz health probe (infrastructure concern).
    It must not import sqlalchemy.orm — no ORM query construction in the driving adapter.
    """
    for _, module in _cairn_imports(SRC / "cairn" / "api.py"):
        assert not module.startswith("sqlalchemy.orm"), (
            f"api.py must not import sqlalchemy.orm directly: {module}"
        )
