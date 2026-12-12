from __future__ import annotations

import importlib.util
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config

from alembic import command
from cairn.core.config import Settings, get_settings
from cairn.runtime import Runtime, create_runtime

ROOT = Path(__file__).resolve().parents[1]

_gen_spec = importlib.util.spec_from_file_location(
    "make_sample_resume",
    ROOT / "tests" / "fixtures" / "make_sample_resume.py",
)
_gen = importlib.util.module_from_spec(_gen_spec)  # type: ignore[arg-type]
_gen_spec.loader.exec_module(_gen)  # type: ignore[union-attr]


@pytest.fixture
def runtime(tmp_path: Path) -> Iterator[Runtime]:
    database_url = f"sqlite:///{tmp_path / 'test.db'}"
    previous = os.environ.get("CAIRN_DATABASE_URL")
    os.environ["CAIRN_DATABASE_URL"] = database_url
    get_settings.cache_clear()
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")
    settings = Settings(
        database_url=database_url,
        source_storage=tmp_path / "sources",
        workspace_config_path=tmp_path / "workspace.json",
    )
    value = create_runtime(settings)
    yield value
    value.engine.dispose()
    if previous is None:
        os.environ.pop("CAIRN_DATABASE_URL", None)
    else:
        os.environ["CAIRN_DATABASE_URL"] = previous
    get_settings.cache_clear()


@pytest.fixture(scope="session")
def resume_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("resumes") / "synthetic_candidate.pdf"
    _gen.generate_resume_a(path)
    return path


@pytest.fixture(scope="session")
def resume_path_b(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("resumes_b") / "resume_b.pdf"
    _gen.generate_resume_b(path)
    return path


@pytest.fixture
def fixture_dir() -> Path:
    return ROOT / "tests" / "fixtures"
