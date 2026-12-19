"""Stage 8: onboarding's resume-import step — the file picker wired to
`ProfileService.ingest_resume`, with a review summary before continuing.
Uses the synthetic `resume_path` fixture — never the owner's real resume."""

from __future__ import annotations

import asyncio
from pathlib import Path

from textual.widgets import Button, Static

from cairn.tui.app import CairnApp
from cairn.tui.file_picker import FilePickerScreen
from cairn.tui.onboarding import (
    PreferencesScreen,
    ProfileReviewScreen,
    ResumeImportScreen,
    SourcesScreen,
)
from cairn.tui.screens import DashboardScreen


async def _reach_resume_step(pilot) -> None:
    app = pilot.app
    app.screen.query_one("#create_workspace", Button).press()
    await pilot.pause()
    app.screen.query_one("#continue_onboarding", Button).press()
    await pilot.pause()
    app.screen.query_one("#continue", Button).press()
    await pilot.pause()
    assert isinstance(app.screen, ResumeImportScreen)


def test_skip_resume_advances_without_importing_anything(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await _reach_resume_step(pilot)
            app.screen.query_one("#skip_resume", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, ProfileReviewScreen)
            assert "No resume imported" in str(
                app.screen.query_one("#review-title", Static).renderable
            )
            app.screen.query_one("#confirm_profile", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, PreferencesScreen)
            app.screen.query_one("#skip", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, SourcesScreen)
            app.screen.query_one("#skip_sources", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)

    asyncio.run(scenario())


def test_choosing_a_resume_parses_it_and_shows_review_summary(runtime, resume_path: Path) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await _reach_resume_step(pilot)

            app.screen.query_one("#choose_file", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, FilePickerScreen)

            # Navigate the synthetic fixture's directory tree down to the file.
            picker = app.screen
            picker._dir = resume_path.parent
            picker._refresh()
            await pilot.pause()
            picker._confirm_selection(resume_path)
            await pilot.pause()

            assert isinstance(app.screen, ProfileReviewScreen)
            summary = str(app.screen.query_one("#review-summary", Static).renderable)
            assert "Resume parsed" in summary
            assert "Skills identified" in summary

            app.screen.query_one("#confirm_profile", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, PreferencesScreen)
            app.screen.query_one("#skip", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, SourcesScreen)
            app.screen.query_one("#skip_sources", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)

            profile = runtime.profiles.get_profile("candidate-1")
            assert profile["entities"]

    asyncio.run(scenario())


def test_invalid_file_shows_error_and_does_not_advance(runtime, tmp_path: Path) -> None:
    bogus = tmp_path / "not_really_a.pdf"
    bogus.write_bytes(b"this is not a pdf")
    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await _reach_resume_step(pilot)

            app.screen.query_one("#choose_file", Button).press()
            await pilot.pause()
            picker = app.screen
            assert isinstance(picker, FilePickerScreen)
            picker._dir = bogus.parent
            picker._refresh()
            picker._confirm_selection(bogus)
            await pilot.pause()

            assert isinstance(app.screen, ResumeImportScreen)
            error = str(app.screen.query_one("#resume-error", Static).renderable)
            assert "Could not import" in error

    asyncio.run(scenario())
