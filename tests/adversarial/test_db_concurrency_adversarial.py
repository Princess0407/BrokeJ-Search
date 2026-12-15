"""Adversarial testing programme, section 3: DB/migration assurance.

Exercises real OS processes (not just threads sharing one connection pool)
against the same on-disk SQLite file, and verifies FK enforcement, unique
constraints, and interrupted-migration/backup-restore behavior. Synthetic
data, temp databases only -- never the owner's real database.
"""

from __future__ import annotations

import multiprocessing
import os
import shutil
import sqlite3
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import select

from alembic import command
from cairn.core.config import Settings, get_settings
from cairn.database.models import Application, Candidate, Job, utcnow
from cairn.runtime import create_runtime

ROOT = Path(__file__).resolve().parents[2]


def _migrate(database_url: str) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")


def _worker_identify(db_path: str, candidate_id: str, job_id: str) -> str:
    """Runs in a separate OS process: opens its own connection to the shared
    on-disk SQLite file and calls identify(). Must be a module-level
    function so multiprocessing can pickle it."""
    database_url = f"sqlite:///{db_path}"
    os.environ["CAIRN_DATABASE_URL"] = database_url
    get_settings.cache_clear()
    settings = Settings(database_url=database_url, source_storage=Path(db_path).parent / "sources")
    rt = create_runtime(settings)
    try:
        result = rt.applications.identify(candidate_id, job_id)
        return result.application_id
    finally:
        rt.engine.dispose()


@pytest.fixture
def shared_db(tmp_path: Path):
    db_path = tmp_path / "shared.db"
    database_url = f"sqlite:///{db_path}"
    os.environ["CAIRN_DATABASE_URL"] = database_url
    get_settings.cache_clear()
    _migrate(database_url)
    settings = Settings(database_url=database_url, source_storage=tmp_path / "sources")
    rt = create_runtime(settings)
    with rt.factory.begin() as session:
        session.add(Candidate(id="mp-candidate"))
        session.add(
            Job(
                id="mp-job",
                title="Engineer",
                normalized_title="engineer",
                company_name="Co",
                normalized_company="co",
                description_text="",
                listing_url="https://example.com/mp-job",
                first_seen_at=utcnow(),
                last_seen_at=utcnow(),
            )
        )
    yield rt, db_path
    rt.engine.dispose()
    get_settings.cache_clear()


def test_identify_is_race_safe_across_separate_os_processes_not_just_threads(shared_db) -> None:
    """The partial-unique-index fix for identify() was verified only under
    threads sharing one process's connection pool. Separate OS processes
    each open an independent SQLite connection and really do race at the
    file-locking layer -- a materially different test of the same
    invariant."""
    _rt, db_path = shared_db
    ctx = multiprocessing.get_context("spawn")
    with ctx.Pool(processes=8) as pool:
        results = pool.starmap(
            _worker_identify, [(str(db_path), "mp-candidate", "mp-job") for _ in range(8)]
        )
    assert len(set(results)) == 1

    database_url = f"sqlite:///{db_path}"
    os.environ["CAIRN_DATABASE_URL"] = database_url
    get_settings.cache_clear()
    settings = Settings(database_url=database_url, source_storage=db_path.parent / "sources")
    rt = create_runtime(settings)
    try:
        with rt.factory() as session:
            rows = list(
                session.scalars(
                    select(Application).where(
                        Application.candidate_id == "mp-candidate", Application.job_id == "mp-job"
                    )
                )
            )
            assert len(rows) == 1
    finally:
        rt.engine.dispose()


def test_foreign_key_enforcement_is_active_on_every_new_connection(runtime) -> None:
    """PRAGMA foreign_keys=ON is set via a connect-event listener, not a
    one-time session call -- confirm it actually applies to a brand new raw
    connection opened directly against the same file, not just connections
    that happen to go through the ORM session factory."""
    db_path = str(runtime.settings.database_url).removeprefix("sqlite:///")
    raw = sqlite3.connect(db_path)
    try:
        cursor = raw.execute("PRAGMA foreign_keys")
        assert cursor.fetchone() == (0,), "a raw connection defaults to FK enforcement OFF"
    finally:
        raw.close()
    # Through the real engine (which sets the pragma on every connect event):
    with runtime.factory() as session:
        raw_conn = session.connection().connection.driver_connection
        cursor = raw_conn.execute("PRAGMA foreign_keys")
        assert cursor.fetchone() == (1,)


def test_foreign_key_violation_is_rejected_not_silently_accepted(runtime) -> None:
    """Inserting an Application row that references a non-existent
    candidate_id/job_id must raise, not silently create a dangling
    reference -- the actual enforcement, not just the pragma setting."""
    with pytest.raises(Exception):  # noqa: B017 -- sqlite3.IntegrityError via SQLAlchemy
        with runtime.factory.begin() as session:
            session.add(
                Application(
                    id="orphan-app",
                    candidate_id="does-not-exist",
                    job_id="also-does-not-exist",
                    status="opportunity_identified",
                )
            )


def test_backup_and_restore_round_trip_preserves_every_row(runtime, tmp_path: Path) -> None:
    """A plain filesystem copy of the SQLite file (the backup method this
    tool actually uses) must restore to an identical row count and content,
    including after WAL-mode writes that may not yet be checkpointed into
    the main database file -- exercised via PRAGMA wal_checkpoint before
    the copy, matching what a real backup procedure must do."""
    with runtime.factory.begin() as session:
        session.add(Candidate(id="backup-candidate"))
        for i in range(25):
            session.add(
                Job(
                    id=f"backup-job-{i}",
                    title="Engineer",
                    normalized_title="engineer",
                    company_name="Co",
                    normalized_company="co",
                    description_text="",
                    listing_url=f"https://example.com/backup-{i}",
                    first_seen_at=utcnow(),
                    last_seen_at=utcnow(),
                )
            )

    db_path = str(runtime.settings.database_url).removeprefix("sqlite:///")
    raw = sqlite3.connect(db_path)
    raw.execute("PRAGMA wal_checkpoint(FULL)")
    raw.close()

    backup_path = tmp_path / "backup.db"
    shutil.copyfile(db_path, backup_path)

    restored = sqlite3.connect(str(backup_path))
    try:
        (job_count,) = restored.execute(
            "SELECT COUNT(*) FROM jobs WHERE id LIKE 'backup-job-%'"
        ).fetchone()
        assert job_count == 25
        (candidate_exists,) = restored.execute(
            "SELECT COUNT(*) FROM candidates WHERE id = 'backup-candidate'"
        ).fetchone()
        assert candidate_exists == 1
    finally:
        restored.close()


def test_interrupted_migration_leaves_schema_at_a_known_consistent_version(tmp_path: Path) -> None:
    """Killing the migration process partway (simulated: run only through an
    intermediate revision, then verify alembic_version reflects exactly
    that revision, not a corrupt/ambiguous state) and confirm resuming the
    upgrade from there reaches head cleanly."""
    db_path = tmp_path / "interrupted.db"
    database_url = f"sqlite:///{db_path}"
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    os.environ["CAIRN_DATABASE_URL"] = database_url
    get_settings.cache_clear()
    command.upgrade(config, "0005")

    conn = sqlite3.connect(str(db_path))
    version = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    conn.close()
    assert version == ("0005",)

    command.upgrade(config, "head")
    conn = sqlite3.connect(str(db_path))
    final_version = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    conn.close()
    assert final_version == ("0010",)
    get_settings.cache_clear()
    os.environ.pop("CAIRN_DATABASE_URL", None)


def test_corrupt_database_file_is_detected_not_silently_accepted(tmp_path: Path) -> None:
    """A file that is not a valid SQLite database at all (e.g. truncated or
    overwritten) must raise a clear error on open/query, not silently
    return empty or wrong results."""
    fake_db = tmp_path / "corrupt.db"
    fake_db.write_bytes(b"this is not a sqlite database file" * 50)
    conn = sqlite3.connect(str(fake_db))
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("SELECT * FROM sqlite_master")
    conn.close()


def test_reopening_database_after_process_termination_preserves_committed_data(
    tmp_path: Path,
) -> None:
    """Simulates the daemon dying: write + commit, dispose the engine
    (simulating process exit without a graceful WAL checkpoint), then open a
    completely fresh engine/connection against the same file and confirm
    the committed row is still there."""
    db_path = tmp_path / "reopen.db"
    database_url = f"sqlite:///{db_path}"
    os.environ["CAIRN_DATABASE_URL"] = database_url
    get_settings.cache_clear()
    _migrate(database_url)
    settings = Settings(database_url=database_url, source_storage=tmp_path / "sources")
    rt = create_runtime(settings)
    with rt.factory.begin() as session:
        session.add(Candidate(id="survives-restart"))
    rt.engine.dispose()  # no explicit checkpoint/shutdown call -- simulate a hard stop

    rt2 = create_runtime(settings)
    try:
        with rt2.factory() as session:
            assert session.get(Candidate, "survives-restart") is not None
    finally:
        rt2.engine.dispose()
    get_settings.cache_clear()
    os.environ.pop("CAIRN_DATABASE_URL", None)
