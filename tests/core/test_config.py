"""Tests for CAIRN_ prefix, legacy BROKEJ_ fallback, precedence, and conflict warning."""

from __future__ import annotations

import subprocess
import sys
import warnings

import pytest

from cairn.core.config import Settings, get_settings


def test_cairn_prefix_works(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAIRN_LOG_LEVEL", "DEBUG")
    s = Settings()
    assert s.log_level == "DEBUG"


def test_legacy_brokej_prefix_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BROKEJ_LOG_LEVEL", "WARNING")
    s = Settings()
    assert s.log_level == "WARNING"


def test_cairn_takes_precedence_over_brokej(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAIRN_LOG_LEVEL", "ERROR")
    monkeypatch.setenv("BROKEJ_LOG_LEVEL", "DEBUG")
    s = Settings()
    assert s.log_level == "ERROR"


def test_conflict_emits_user_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAIRN_DATABASE_URL", "sqlite:///./data/cairn.db")
    monkeypatch.setenv("BROKEJ_DATABASE_URL", "sqlite:///./data/other.db")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        Settings()
    messages = [str(w.message) for w in caught if issubclass(w.category, UserWarning)]
    assert any("BROKEJ_DATABASE_URL" in m and "CAIRN_DATABASE_URL" in m for m in messages)


def test_conflict_warning_no_values_exposed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAIRN_DATABASE_URL", "sqlite:///./data/cairn_secret.db")
    monkeypatch.setenv("BROKEJ_DATABASE_URL", "sqlite:///./data/legacy_secret.db")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        Settings()
    for w in caught:
        msg = str(w.message)
        assert "cairn_secret" not in msg
        assert "legacy_secret" not in msg


def test_no_warning_when_only_cairn_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAIRN_LOG_LEVEL", "INFO")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        Settings()
    user_warnings = [w for w in caught if issubclass(w.category, UserWarning)]
    assert not user_warnings


def test_no_warning_when_both_agree(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAIRN_LOG_LEVEL", "INFO")
    monkeypatch.setenv("BROKEJ_LOG_LEVEL", "INFO")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        Settings()
    user_warnings = [w for w in caught if issubclass(w.category, UserWarning)]
    assert not user_warnings


def test_no_duplicate_warnings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAIRN_LOG_LEVEL", "ERROR")
    monkeypatch.setenv("BROKEJ_LOG_LEVEL", "DEBUG")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        Settings()
        Settings()  # second call same env — same message, same source location
    matches = [
        w
        for w in caught
        if issubclass(w.category, UserWarning) and "BROKEJ_LOG_LEVEL" in str(w.message)
    ]
    # Python deduplicates same (message, category, module, lineno) by default;
    # with simplefilter("always") each occurrence is recorded — two Settings() calls = 2 warnings.
    # What matters: each individual Settings() produces exactly one warning per conflicting pair.
    assert len(matches) == 2  # one per Settings() call, not more


def test_conflict_warning_visible_under_default_filters() -> None:
    """Confirm UserWarning reaches stderr under Python's default warning filters."""
    code = (
        "import os, sys; "
        "os.environ['CAIRN_DATABASE_URL'] = 'sqlite:///a.db'; "
        "os.environ['BROKEJ_DATABASE_URL'] = 'sqlite:///b.db'; "
        "sys.path.insert(0, 'src'); "
        "from cairn.core.config import Settings; "
        "Settings()"
    )
    result = subprocess.run(
        [sys.executable, "-W", "default", "-c", code],
        capture_output=True,
        text=True,
    )
    assert "BROKEJ_DATABASE_URL" in result.stderr, (
        f"Warning not visible under default filters.\nstderr: {result.stderr!r}"
    )
    assert "CAIRN_DATABASE_URL" in result.stderr


def test_defaults_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in [
        "CAIRN_DATABASE_URL",
        "CAIRN_LOG_LEVEL",
        "CAIRN_HTTP_TIMEOUT_SECONDS",
        "BROKEJ_DATABASE_URL",
        "BROKEJ_LOG_LEVEL",
    ]:
        monkeypatch.delenv(key, raising=False)
    s = Settings()
    assert s.database_url == "sqlite:///./data/brokej.db"
    assert s.log_level == "INFO"
    assert s.http_timeout_seconds == 20


def test_get_settings_cache_clears(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("CAIRN_LOG_LEVEL", "DEBUG")
    s = get_settings()
    assert s.log_level == "DEBUG"
    get_settings.cache_clear()
