"""Stage 9 (second half): the sources + first discovery cycle onboarding
step. Discovery must run even without any LLM provider configured (No-LLM
mode) -- this exercises the real `DiscoveryService` against a fake in-process
connector, never a real network call."""

from __future__ import annotations

import asyncio

from textual.widgets import Button

from cairn.discovery.schemas import ConnectorPage, JobObservation
from cairn.tui.app import CairnApp
from cairn.tui.onboarding import (
    PreferencesScreen,
    ProfileReviewScreen,
    ProviderScreen,
    ResumeImportScreen,
    SourcesScreen,
)
from cairn.tui.screens import DashboardScreen
from cairn.tui.settings_screen import SettingsScreen


class _FakeRemotiveConnector:
    connector_type = "remotive"

    def __init__(self, client, board_identifier, company_name, config=None) -> None:
        pass

    async def fetch(self, checkpoint=None):
        yield ConnectorPage(
            jobs=[
                JobObservation(
                    source_job_id="remote-1",
                    title="Remote Backend Engineer",
                    company_name="Example Remote Co",
                    description_text="Build a remote-first backend.",
                    listing_url="https://remotive.example/jobs/remote-1",
                    application_url="https://remotive.example/apply/remote-1",
                    locations=["Remote"],
                    employment_type="full_time",
                    opportunity_type="full_time",
                    raw={"id": "remote-1"},
                    field_origins={"title": "source_stated"},
                )
            ],
            checkpoint={"complete": True},
        )


async def _reach_sources_step(pilot) -> None:
    app = pilot.app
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


def test_skip_sources_finishes_onboarding_without_a_discovery_run(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await _reach_sources_step(pilot)
            app.screen.query_one("#skip_sources", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)
            assert runtime.discovery.list_sources() == []

    asyncio.run(scenario())


def test_enable_remotive_runs_discovery_in_no_llm_mode_and_populates_dashboard(
    runtime, monkeypatch
) -> None:
    from cairn.discovery import service as discovery_service_module

    monkeypatch.setitem(discovery_service_module.CONNECTORS, "remotive", _FakeRemotiveConnector)

    assert runtime.llm.providers == {}  # confirms this really is No-LLM mode

    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await _reach_sources_step(pilot)
            app.screen.query_one("#enable_and_run", Button).press()
            await pilot.pause()
            # The screen settles on a status line, then a real 1s timer
            # before advancing -- wait it out rather than racing it.
            await asyncio.sleep(1.5)
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)

            sources = runtime.discovery.list_sources()
            assert len(sources) == 1
            assert sources[0]["connector_type"] == "remotive"
            jobs = runtime.discovery.list_jobs()
            assert len(jobs) == 1
            assert jobs[0]["title"] == "Remote Backend Engineer"

    asyncio.run(scenario())
