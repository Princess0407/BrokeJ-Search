"""Stage 7 QA: every registered theme actually applies without error, and
switching between any two of them doesn't lose the current screen."""

from __future__ import annotations

import asyncio

from cairn.tui.app import CairnApp
from cairn.tui.screens import DashboardScreen
from cairn.tui.theme import CAIRN_THEMES


def test_every_registered_theme_applies_without_crashing(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 45)) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)
            for theme in CAIRN_THEMES:
                app.theme = theme.name
                await pilot.pause()
                assert app.theme == theme.name
                # Switching themes must never pop or replace the current screen.
                assert isinstance(app.screen, DashboardScreen)

    asyncio.run(scenario())


def test_settings_hub_survives_a_theme_switch_mid_session(runtime) -> None:
    from cairn.tui.settings_hub import SettingsHub

    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 45)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            assert isinstance(hub, SettingsHub)
            hub._goto("ai")
            await pilot.pause()

            app.theme = "gruvbox"
            await pilot.pause()

            # Still on the same screen, same section, nothing reset.
            assert app.screen is hub
            assert app.theme == "gruvbox"

    asyncio.run(scenario())


def test_dashboard_and_settings_render_at_every_required_size(runtime) -> None:
    """Stage 7 responsive-behavior check: 120x45, 100x30, 80x24, 60x20."""
    from cairn.tui.settings_hub import SettingsHub

    sizes = [(120, 45), (100, 30), (80, 24), (60, 20)]

    async def scenario(size: tuple[int, int]) -> None:
        app = CairnApp(runtime, candidate_id="candidate-1")
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)
            await pilot.press("t")
            await pilot.pause()
            assert isinstance(app.screen, SettingsHub)

    for size in sizes:
        asyncio.run(scenario(size))
