"""Stages 5-8: first-run local workspace creation (Welcome), the onboarding
theme step (reusing Settings), AI provider configuration, and resume import."""

from __future__ import annotations

import asyncio

from textual.widgets import Button

from cairn.tui.app import CairnApp
from cairn.tui.onboarding import (
    PreferencesScreen,
    ProfileReviewScreen,
    ProviderScreen,
    ResumeImportScreen,
    SourcesScreen,
    WelcomeScreen,
)
from cairn.tui.screens import DashboardScreen
from cairn.tui.settings_screen import SettingsScreen
from cairn.tui.workspace import WorkspaceConfig, load_workspace_config, save_workspace_config


async def _walk_through_onboarding(pilot) -> None:
    """Welcome -> Theme (Settings reused, Continue) -> Provider (No-LLM,
    Continue) -> Resume (Skip) -> Profile review (Confirm) -> Preferences
    (Skip) -> Dashboard."""
    app = pilot.app
    assert isinstance(app.screen, WelcomeScreen)
    app.screen.query_one("#create_workspace", Button).press()
    await pilot.pause()

    assert isinstance(app.screen, SettingsScreen)
    app.screen.query_one("#continue_onboarding", Button).press()
    await pilot.pause()

    assert isinstance(app.screen, ProviderScreen)
    app.screen.query_one("#continue", Button).press()
    await pilot.pause()

    assert isinstance(app.screen, ResumeImportScreen)
    app.screen.query_one("#skip_resume", Button).press()
    await pilot.pause()

    assert isinstance(app.screen, ProfileReviewScreen)
    app.screen.query_one("#confirm_profile", Button).press()
    await pilot.pause()

    assert isinstance(app.screen, PreferencesScreen)
    app.screen.query_one("#skip", Button).press()
    await pilot.pause()

    assert isinstance(app.screen, SourcesScreen)
    app.screen.query_one("#skip_sources", Button).press()
    await pilot.pause()


def test_onboarding_off_by_default_goes_straight_to_dashboard(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)

    asyncio.run(scenario())


def test_onboarding_shows_welcome_screen_first(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            assert isinstance(app.screen, WelcomeScreen)
            assert "Welcome to Cairn" in str(app.screen.query_one("#welcome-title").renderable)
            assert "WELCOME" in str(app.screen.query_one("#step-label").renderable)

    asyncio.run(scenario())


def test_create_workspace_advances_to_theme_step_and_records_it(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            assert isinstance(app.screen, WelcomeScreen)
            app.screen.query_one("#create_workspace", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, SettingsScreen)
            assert load_workspace_config(runtime.settings).onboarding_step == "theme"

    asyncio.run(scenario())


def test_full_onboarding_sequence_reaches_dashboard_and_marks_complete(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await _walk_through_onboarding(pilot)
            assert isinstance(app.screen, DashboardScreen)
            assert load_workspace_config(runtime.settings).onboarding_complete is True

    asyncio.run(scenario())


def test_no_llm_mode_continue_configures_nothing(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await _walk_through_onboarding(pilot)
            assert runtime.llm.providers == {}
            assert load_workspace_config(runtime.settings).llm_providers == []

    asyncio.run(scenario())


def test_provider_screen_configures_local_provider(runtime) -> None:
    from textual.widgets import Input, Select

    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            app.screen.query_one("#create_workspace", Button).press()
            await pilot.pause()
            app.screen.query_one("#continue_onboarding", Button).press()
            await pilot.pause()

            assert isinstance(app.screen, ProviderScreen)
            app.screen.query_one("#mode_select", Select).value = "local"
            await pilot.pause()
            app.screen.query_one("#local_base_url", Input).value = "http://127.0.0.1:11434/v1"
            app.screen.query_one("#local_model", Input).value = "llama3"
            app.screen.query_one("#continue", Button).press()
            await pilot.pause()

            assert isinstance(app.screen, ResumeImportScreen)
            app.screen.query_one("#skip_resume", Button).press()
            await pilot.pause()

            assert isinstance(app.screen, ProfileReviewScreen)
            app.screen.query_one("#confirm_profile", Button).press()
            await pilot.pause()

            assert isinstance(app.screen, PreferencesScreen)
            app.screen.query_one("#skip", Button).press()
            await pilot.pause()

            assert isinstance(app.screen, SourcesScreen)
            app.screen.query_one("#skip_sources", Button).press()
            await pilot.pause()

            assert isinstance(app.screen, DashboardScreen)
            assert "local" in runtime.llm.providers
            config = load_workspace_config(runtime.settings)
            assert config.llm_providers[0].kind == "local"
            assert config.llm_providers[0].model == "llama3"

    asyncio.run(scenario())


def test_provider_screen_rejects_non_loopback_local_endpoint(runtime) -> None:
    from textual.widgets import Input, Select

    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            app.screen.query_one("#create_workspace", Button).press()
            await pilot.pause()
            app.screen.query_one("#continue_onboarding", Button).press()
            await pilot.pause()

            app.screen.query_one("#mode_select", Select).value = "local"
            await pilot.pause()
            app.screen.query_one("#local_base_url", Input).value = "http://evil.example.com/v1"
            app.screen.query_one("#local_model", Input).value = "llama3"
            app.screen.query_one("#continue", Button).press()
            await pilot.pause()

            # Rejected -- stays on the provider screen, nothing registered.
            assert isinstance(app.screen, ProviderScreen)
            assert "local" not in runtime.llm.providers
            assert "Failed" in str(app.screen.query_one("#test_result").renderable)

    asyncio.run(scenario())


def test_completed_onboarding_skips_welcome_screen(runtime) -> None:
    save_workspace_config(runtime.settings, WorkspaceConfig(onboarding_complete=True))
    # Mirrors how `run()` decides show_onboarding from the persisted flag.
    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=False)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)

    asyncio.run(scenario())


def test_splash_then_onboarding_then_dashboard(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1", show_splash=True, show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            await pilot.press("x")  # skip splash
            await pilot.pause()
            await _walk_through_onboarding(pilot)
            assert isinstance(app.screen, DashboardScreen)

    asyncio.run(scenario())
