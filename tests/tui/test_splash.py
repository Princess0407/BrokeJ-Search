"""Startup dissolve sequence: skip-on-key, no-TTY fallback, deterministic
frames, narrow-terminal fallback sequence, and transition into the dashboard.
"""

from __future__ import annotations

import asyncio

from cairn.tui.app import CairnApp
from cairn.tui.dissolve import dissolve, fits_at_width
from cairn.tui.screens import DashboardScreen
from cairn.tui.splash import TAGLINE, SplashScreen


def test_dissolve_frames_are_deterministic() -> None:
    frame = dissolve(["CAIRN", "YOUR NEXT FOOTHOLD"], cols=64, rows=13)
    assert frame(1.0) == frame(1.0)
    assert frame(1.0) != frame(3.0)


def test_full_tagline_fits_at_wide_terminal_but_not_narrow() -> None:
    assert fits_at_width(["CAIRN", "YOUR NEXT FOOTHOLD"], 120, 30)
    assert not fits_at_width(["CAIRN", "YOUR NEXT FOOTHOLD"], 64, 13)
    assert fits_at_width(["CAIRN", "YOUR NEXT", "FOOTHOLD"], 64, 13)


def test_splash_screen_skips_on_keypress_and_shows_dashboard(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1", show_splash=True)

    async def scenario() -> None:
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, SplashScreen)
            await pilot.press("x")
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)

    asyncio.run(scenario())


def test_splash_disabled_by_default_goes_straight_to_dashboard(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)

    asyncio.run(scenario())


def test_narrow_terminal_uses_segmented_fallback_words(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1", show_splash=True)

    async def scenario() -> None:
        async with app.run_test(size=(64, 13)) as pilot:
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, SplashScreen)
            assert screen._words == ["CAIRN", "YOUR NEXT", "FOOTHOLD"]
            await pilot.press("x")

    asyncio.run(scenario())


def test_splash_settles_on_tagline_text_before_finishing(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1", show_splash=True)

    async def scenario() -> None:
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, SplashScreen)
            screen._settle()
            await pilot.pause()
            assert str(screen.query_one("#splash-text").renderable) == TAGLINE

    asyncio.run(scenario())
