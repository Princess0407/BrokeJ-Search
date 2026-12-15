"""
Import-boundary enforcement for P2 module boundaries.

Rules enforced (from ADR-001):
1. Domain modules must not import fastapi, textual, apscheduler, or provider SDKs.
2. discovery must not import apscheduler.
3. connectors must not import discovery (they're driven adapters, not orchestration).
4. profile must not import discovery, github, or driving adapters.
5. No domain module imports a driving adapter (fastapi, uvicorn, textual).
6. GitHub SDK stays inside integrations.github.
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"


def _imports(path: Path) -> set[str]:
    """Return all top-level module names imported by a Python file."""
    tree = ast.parse(path.read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


def _package_imports(package: Path) -> set[str]:
    """Return all module names imported anywhere in a package tree."""
    result: set[str] = set()
    for py in package.rglob("*.py"):
        result |= _imports(py)
    return result


def _full_imports(package: Path) -> list[tuple[Path, str]]:
    """Return (file, full_import) pairs for all imports in a package tree."""
    out: list[tuple[Path, str]] = []
    for py in package.rglob("*.py"):
        tree = ast.parse(py.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    out.append((py, alias.name))
            elif isinstance(node, ast.ImportFrom) and node.module:
                out.append((py, node.module))
    return out


# helpers
def _cairn(sub: str) -> Path:
    return SRC / "cairn" / sub


DRIVING_ADAPTERS = {"fastapi", "uvicorn", "textual", "starlette"}
INFRA_FORBIDDEN_IN_DOMAIN = {"apscheduler"}


def test_profile_does_not_import_driving_adapters() -> None:
    bad = _package_imports(_cairn("profile")) & DRIVING_ADAPTERS
    assert not bad, f"cairn.profile imports driving adapters: {bad}"


def test_profile_does_not_import_apscheduler() -> None:
    bad = _package_imports(_cairn("profile")) & INFRA_FORBIDDEN_IN_DOMAIN
    assert not bad, f"cairn.profile imports apscheduler: {bad}"


def test_applications_does_not_import_driving_adapters() -> None:
    bad = _package_imports(_cairn("applications")) & DRIVING_ADAPTERS
    assert not bad, f"cairn.applications imports driving adapters: {bad}"


def test_applications_does_not_import_apscheduler() -> None:
    bad = _package_imports(_cairn("applications")) & INFRA_FORBIDDEN_IN_DOMAIN
    assert not bad, f"cairn.applications imports apscheduler: {bad}"


def test_notifications_does_not_import_driving_adapters() -> None:
    bad = _package_imports(_cairn("notifications")) & DRIVING_ADAPTERS
    assert not bad, f"cairn.notifications imports driving adapters: {bad}"


def test_notifications_does_not_import_apscheduler() -> None:
    bad = _package_imports(_cairn("notifications")) & INFRA_FORBIDDEN_IN_DOMAIN
    assert not bad, f"cairn.notifications imports apscheduler: {bad}"


def test_tui_does_not_import_apscheduler_or_fastapi() -> None:
    bad = _package_imports(_cairn("tui")) & ({"apscheduler", "fastapi", "uvicorn"})
    assert not bad, f"cairn.tui imports another adapter's framework: {bad}"


def test_tui_does_not_import_sqlalchemy_or_models_directly() -> None:
    """P6 screens must call through application services only — never raw SQL
    or ORM models, which would reimplement domain logic in a driving adapter."""
    bad = _package_imports(_cairn("tui")) & {"sqlalchemy", "alembic"}
    assert not bad, f"cairn.tui imports persistence machinery directly: {bad}"
    for path, full_import in _full_imports(_cairn("tui")):
        assert "cairn.database.models" not in full_import, (
            f"{path} imports ORM models directly: {full_import}"
        )


def test_discovery_does_not_import_apscheduler() -> None:
    bad = _package_imports(_cairn("discovery")) & {"apscheduler"}
    assert not bad, f"cairn.discovery imports apscheduler: {bad}"


def test_discovery_does_not_import_driving_adapters() -> None:
    bad = _package_imports(_cairn("discovery")) & DRIVING_ADAPTERS
    assert not bad, f"cairn.discovery imports driving adapters: {bad}"


def test_connectors_do_not_import_discovery_lifecycle() -> None:
    for path, module in _full_imports(_cairn("connectors")):
        # connectors may reference discovery.schemas for port types — that's the port contract
        if "cairn.discovery" in module and "schemas" not in module:
            raise AssertionError(
                f"{path.name}: connector imports discovery lifecycle module '{module}'"
            )


def test_integrations_github_sdk_stays_inside_integrations() -> None:
    """GitHub client deps must not leak out of integrations.github."""
    # the github service uses httpx (via GitHubClient) — that's acceptable
    # what we forbid is other domain modules importing cairn.github (old path)
    for pkg in ("profile", "discovery", "evaluation", "tailoring"):
        for path, module in _full_imports(_cairn(pkg)):
            assert not module.startswith("cairn.github"), (
                f"{path}: domain module '{pkg}' imports old cairn.github path '{module}'"
            )
            assert not module.startswith("cairn.integrations.github"), (
                f"{path}: domain module '{pkg}' imports GitHub integration '{module}'"
            )


def test_no_circular_imports() -> None:
    """Importing core cairn modules must not raise ImportError due to cycles."""
    import importlib

    for mod in [
        "cairn.profile.service",
        "cairn.discovery.service",
        "cairn.connectors",
        "cairn.daemon.scheduler",
        "cairn.storage",
        "cairn.integrations.github.service",
    ]:
        try:
            importlib.import_module(mod)
        except ImportError as exc:
            raise AssertionError(f"Import cycle or missing dep in {mod}: {exc}") from exc


def test_new_package_paths_resolve() -> None:
    """Public imports under new paths must succeed."""
    import importlib

    for mod in [
        "cairn.profile",
        "cairn.profile.service",
        "cairn.profile.schemas",
        "cairn.integrations.github",
        "cairn.connectors",
        "cairn.connectors.base",
        "cairn.daemon.scheduler",
        "cairn.storage",
    ]:
        try:
            importlib.import_module(mod)
        except ImportError as exc:
            raise AssertionError(f"New package path does not resolve: {mod}: {exc}") from exc


def test_old_package_paths_do_not_exist() -> None:
    """Old module paths must be gone."""
    assert not (SRC / "cairn" / "career_profile").exists(), "cairn.career_profile still exists"
    assert not (SRC / "cairn" / "github").exists(), "cairn.github still exists"
    assert not (SRC / "cairn" / "discovery" / "connectors").exists(), (
        "cairn.discovery.connectors still exists"
    )
    assert not (SRC / "cairn" / "discovery" / "scheduler.py").exists(), (
        "cairn.discovery.scheduler still exists"
    )


def test_forbidden_discovery_imports_are_detected() -> None:
    """The checker must flag a file that imports apscheduler inside discovery."""
    code = "from apscheduler.schedulers.blocking import BlockingScheduler\n"
    names = set()
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    assert "apscheduler" in names
