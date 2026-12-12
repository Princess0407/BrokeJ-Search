"""P4 migration (0008): fresh install, upgrade-from-0007, FK/unique enforcement, downgrade."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from alembic import command
from cairn.core.config import get_settings
from cairn.database.models import LlmProviderConsent, utcnow

_P4_TABLES = {"llm_provider_consent", "llm_attribution", "embedding_indexes"}


@pytest.fixture
def db_url(tmp_path: Path):
    database = tmp_path / "p4.db"
    url = f"sqlite:///{database}"
    os.environ["CAIRN_DATABASE_URL"] = url
    get_settings.cache_clear()
    yield url
    os.environ.pop("CAIRN_DATABASE_URL", None)
    get_settings.cache_clear()


def test_fresh_install_includes_p4_tables(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    assert _P4_TABLES <= tables
    engine.dispose()


def test_upgrade_from_0007_adds_p4_tables_without_touching_existing_data(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0007")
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
    assert _P4_TABLES <= tables
    with engine.begin() as conn:
        name = conn.execute(
            text("SELECT display_name FROM candidates WHERE id = 'c1'")
        ).scalar_one()
    assert name == "Test Candidate"
    engine.dispose()


def test_unique_constraint_rejects_duplicate_provider_consent(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(db_url)
    now = utcnow()
    with Session(engine) as session, session.begin():
        session.add(
            LlmProviderConsent(
                id="a", provider="hosted", disclosure_acknowledged_at=now, consented_at=now
            )
        )
    with Session(engine) as session, pytest.raises(sa.exc.IntegrityError), session.begin():
        session.add(
            LlmProviderConsent(
                id="b", provider="hosted", disclosure_acknowledged_at=now, consented_at=now
            )
        )
    engine.dispose()


def test_downgrade_removes_p4_tables_but_not_earlier_tables(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.downgrade(config, "0007")
    engine = create_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    assert not (_P4_TABLES & tables)
    assert "applications" in tables and "candidates" in tables
    engine.dispose()
