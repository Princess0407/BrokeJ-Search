"""P8 migration (0010): notification_outbox table, dedup unique constraint, downgrade."""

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
from cairn.database.models import NotificationOutboxEntry, utcnow

_TABLE = "notification_outbox"


@pytest.fixture
def db_url(tmp_path: Path):
    database = tmp_path / "p8.db"
    url = f"sqlite:///{database}"
    os.environ["CAIRN_DATABASE_URL"] = url
    get_settings.cache_clear()
    yield url
    os.environ.pop("CAIRN_DATABASE_URL", None)
    get_settings.cache_clear()


def test_fresh_install_includes_outbox_table(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(db_url)
    assert _TABLE in set(inspect(engine).get_table_names())
    engine.dispose()


def test_dedup_key_unique_constraint_enforced(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(db_url)
    now = utcnow()
    with Session(engine) as session, session.begin():
        session.add(
            NotificationOutboxEntry(
                id="a", kind="x", payload={}, dedup_key="dup", next_attempt_at=now
            )
        )
    with Session(engine) as session, pytest.raises(sa.exc.IntegrityError), session.begin():
        session.add(
            NotificationOutboxEntry(
                id="b", kind="x", payload={}, dedup_key="dup", next_attempt_at=now
            )
        )
    engine.dispose()


def test_check_constraint_rejects_invalid_status(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(db_url)
    with Session(engine) as session, pytest.raises(sa.exc.IntegrityError), session.begin():
        session.execute(
            text(
                "INSERT INTO notification_outbox "
                "(id, kind, payload, dedup_key, status, attempts, next_attempt_at, created_at) "
                "VALUES ('a', 'x', '{}', 'k', 'not_a_status', 0, "
                "'2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
            )
        )
    engine.dispose()


def test_downgrade_removes_table(db_url: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.downgrade(config, "0009")
    engine = create_engine(db_url)
    assert _TABLE not in set(inspect(engine).get_table_names())
    engine.dispose()
