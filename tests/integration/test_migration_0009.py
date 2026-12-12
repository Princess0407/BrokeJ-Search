"""P5 migration (0009): adds tailored_resumes.derivation_record_id (additive FK)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from alembic import command
from cairn.core.config import get_settings


@pytest.fixture
def db_url(tmp_path: Path):
    database = tmp_path / "p5.db"
    url = f"sqlite:///{database}"
    os.environ["CAIRN_DATABASE_URL"] = url
    get_settings.cache_clear()
    yield url
    os.environ.pop("CAIRN_DATABASE_URL", None)
    get_settings.cache_clear()


def test_fresh_install_has_derivation_record_column(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(db_url)
    columns = {c["name"] for c in inspect(engine).get_columns("tailored_resumes")}
    assert "derivation_record_id" in columns
    engine.dispose()


def test_upgrade_from_0008_preserves_existing_rows(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "0008")
    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=ON"))
        conn.execute(
            text(
                "INSERT INTO candidates (id, display_name, created_at, updated_at) "
                "VALUES ('c1', 'Test', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
            )
        )
    engine.dispose()

    command.upgrade(config, "head")

    engine = create_engine(db_url)
    with engine.begin() as conn:
        name = conn.execute(
            text("SELECT display_name FROM candidates WHERE id = 'c1'")
        ).scalar_one()
    assert name == "Test"
    columns = {c["name"] for c in inspect(engine).get_columns("tailored_resumes")}
    assert "derivation_record_id" in columns
    engine.dispose()


def test_downgrade_removes_column_but_not_table(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.downgrade(config, "0008")
    engine = create_engine(db_url)
    columns = {c["name"] for c in inspect(engine).get_columns("tailored_resumes")}
    assert "derivation_record_id" not in columns
    tables = set(inspect(engine).get_table_names())
    assert "tailored_resumes" in tables
    engine.dispose()
