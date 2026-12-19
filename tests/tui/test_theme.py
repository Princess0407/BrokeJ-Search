"""Theme persistence and the dissolve-based theme-switch transition. The
dashboard's `t` binding opens the full Settings hub (`settings_hub.py`,
Stage 3 of the UI design migration) -- its own Appearance-section tests live
in `test_settings_hub.py`; this file keeps the persistence/fallback tests
that don't depend on which screen does the switching, plus the transition
screen's dissolve-skip behavior."""

from __future__ import annotations

import asyncio

from textual.widgets import Button

from cairn.tui.app import CairnApp
from cairn.tui.settings_hub import SettingsHub
from cairn.tui.settings_screen import ThemeTransitionScreen
from cairn.tui.theme import DEFAULT_THEME_NAME
from cairn.tui.workspace import WorkspaceConfig, load_workspace_config, save_workspace_config


def test_default_theme_when_no_workspace_config(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")
    assert app.theme == DEFAULT_THEME_NAME


def test_persisted_theme_is_loaded_on_startup(runtime) -> None:
    save_workspace_config(runtime.settings, WorkspaceConfig(theme="gruvbox"))
    app = CairnApp(runtime, candidate_id="candidate-1")
    assert app.theme == "gruvbox"


def test_unknown_persisted_theme_falls_back_to_default(runtime) -> None:
    save_workspace_config(runtime.settings, WorkspaceConfig(theme="not-a-real-theme"))
    app = CairnApp(runtime, candidate_id="candidate-1")
    assert app.theme == DEFAULT_THEME_NAME


def test_settings_hub_switches_theme_and_persists_via_dissolve_transition(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            assert isinstance(hub, SettingsHub)
            hub._goto("appearance")
            await pilot.pause()
            hub.query_one("#preview-gruvbox", Button).press()
            await pilot.pause()
            hub.query_one("#apply-theme", Button).press()
            await pilot.pause()

            # A ThemeTransitionScreen is pushed; skip it immediately via keypress.
            assert isinstance(app.screen, ThemeTransitionScreen)
            await pilot.press("x")
            await pilot.pause()

            assert app.theme == "gruvbox"
            assert load_workspace_config(runtime.settings).theme == "gruvbox"

    asyncio.run(scenario())


def test_selecting_current_theme_leaves_apply_disabled(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub._goto("appearance")
            await pilot.pause()
            hub.query_one(f"#preview-{DEFAULT_THEME_NAME}", Button).press()
            await pilot.pause()
            # No transition pushed for a no-op selection -- Apply stays disabled.
            assert isinstance(app.screen, SettingsHub)
            assert hub.query_one("#apply-theme", Button).disabled is True

    asyncio.run(scenario())
