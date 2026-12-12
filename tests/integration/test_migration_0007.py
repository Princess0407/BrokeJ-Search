"""P7 migration (0007): fresh install, upgrade-from-0006, FK enforcement, downgrade."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from alembic import command
from cairn.core.config import get_settings

_P7_TABLES = {
    "applications",
    "application_status_events",
    "answer_vault_entries",
    "application_answers",
}


@pytest.fixture
def db_url(tmp_path: Path):
    database = tmp_path / "p7.db"
    url = f"sqlite:///{database}"
    os.environ["CAIRN_DATABASE_URL"] = url
    get_settings.cache_clear()
    yield url
    os.environ.pop("CAIRN_DATABASE_URL", None)
    get_settings.cache_clear()


def test_fresh_install_includes_p7_tables(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    assert _P7_TABLES <= tables
    engine.dispose()


def test_upgrade_from_0006_adds_p7_tables_without_touching_existing_data(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0006")
    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=ON"))
        conn.execute(
            text(
                "INSERT INTO candidates (id, display_name, created_at, updated_at) "
                "VALUES ('c1', 'Test Candidate', '2026-01-01T00:00:00+00:00', "
                "'2026-01-01T00:00:00+00:00')"
            )
        )
    engine.dispose()

    command.upgrade(config, "head")

    engine = create_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    assert _P7_TABLES <= tables
    with engine.begin() as conn:
        name = conn.execute(
            text("SELECT display_name FROM candidates WHERE id = 'c1'")
        ).scalar_one()
    assert name == "Test Candidate"
    engine.dispose()


def test_foreign_key_enforcement_rejects_orphan_application(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(db_url)
    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys=ON"))
        conn.commit()
        with pytest.raises(sa.exc.IntegrityError):
            with conn.begin():
                conn.execute(
                    text(
                        "INSERT INTO applications "
                        "(id, candidate_id, job_id, status, created_at, updated_at) "
                        "VALUES ('a1', 'no-such-candidate', 'no-such-job', "
                        "'opportunity_identified', '2026-01-01T00:00:00+00:00', "
                        "'2026-01-01T00:00:00+00:00')"
                    )
                )
    engine.dispose()


def test_check_constraint_rejects_invalid_status(db_url: str) -> None:
    from sqlalchemy.orm import Session

    from cairn.database.models import Candidate, Job, utcnow

    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(db_url)
    with Session(engine) as session, session.begin():
        session.execute(text("PRAGMA foreign_keys=ON"))
        session.add(Candidate(id="c1"))
        session.add(
            Job(
                id="j1",
                title="t",
                normalized_title="t",
                company_name="c",
                normalized_company="c",
                listing_url="https://x",
                first_seen_at=utcnow(),
                last_seen_at=utcnow(),
            )
        )

    with Session(engine) as session, pytest.raises(sa.exc.IntegrityError), session.begin():
        session.execute(text("PRAGMA foreign_keys=ON"))
        session.execute(
            text(
                "INSERT INTO applications "
                "(id, candidate_id, job_id, status, created_at, updated_at) "
                "VALUES ('a1', 'c1', 'j1', 'not_a_real_status', "
                "'2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
            )
        )
    engine.dispose()


def test_partial_unique_index_rejects_second_active_application(db_url: str) -> None:
    """At most one non-terminal application per candidate/job pair, enforced in SQL
    (not just application code) so a concurrent insert race cannot create duplicates."""
    from sqlalchemy.orm import Session

    from cairn.database.models import Candidate, Job, utcnow

    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(db_url)
    with Session(engine) as session, session.begin():
        session.execute(text("PRAGMA foreign_keys=ON"))
        session.add(Candidate(id="c1"))
        session.add(
            Job(
                id="j1",
                title="t",
                normalized_title="t",
                company_name="c",
                normalized_company="c",
                listing_url="https://x",
                first_seen_at=utcnow(),
                last_seen_at=utcnow(),
            )
        )
        session.execute(
            text(
                "INSERT INTO applications "
                "(id, candidate_id, job_id, status, created_at, updated_at) "
                "VALUES ('a1', 'c1', 'j1', 'opportunity_identified', "
                "'2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
            )
        )

    with Session(engine) as session, pytest.raises(sa.exc.IntegrityError), session.begin():
        session.execute(text("PRAGMA foreign_keys=ON"))
        session.execute(
            text(
                "INSERT INTO applications "
                "(id, candidate_id, job_id, status, created_at, updated_at) "
                "VALUES ('a2', 'c1', 'j1', 'candidate_approved_preparation', "
                "'2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
            )
        )
    engine.dispose()


def test_downgrade_removes_p7_tables_but_not_earlier_tables(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.downgrade(config, "0006")
    engine = create_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    assert not (_P7_TABLES & tables)
    assert "jobs" in tables and "candidates" in tables
    engine.dispose()
