"""Stage 9: onboarding job preferences. The real risk here is
`ProfileService.update_preferences` replacing the *entire* preference set --
these tests confirm the merge preserves the multi-valued role_family/
excluded_category/dsa_focus entries that `_initial_preferences` seeds, and
only ever touches the single-valued fields the candidate actually typed into."""

from __future__ import annotations

import asyncio
from pathlib import Path

from textual.widgets import Button, Input

from cairn.tui.app import CairnApp
from cairn.tui.onboarding import (
    PreferencesScreen,
    ProfileReviewScreen,
    ResumeImportScreen,
    SourcesScreen,
    _merge_preference_updates,
)
from cairn.tui.screens import DashboardScreen


def test_merge_keeps_untouched_items_and_overrides_only_targeted_types() -> None:
    current = [
        {
            "type": "role_family",
            "value": "ML Infrastructure Engineering",
            "state": "target",
            "priority": 1,
        },
        {"type": "role_family", "value": "Inference Engineering", "state": "target", "priority": 2},
        {
            "type": "excluded_category",
            "value": "Blockchain / Web3",
            "state": "avoid",
            "priority": None,
        },
        {"type": "location", "value": None, "state": "unknown", "priority": None},
    ]
    merged = _merge_preference_updates(current, {"location": "Remote, Bengaluru"})

    role_families = [item for item in merged if item["preference_type"] == "role_family"]
    assert len(role_families) == 2
    assert {item["value"] for item in role_families} == {
        "ML Infrastructure Engineering",
        "Inference Engineering",
    }
    excluded = [item for item in merged if item["preference_type"] == "excluded_category"]
    assert excluded == [
        {
            "preference_type": "excluded_category",
            "value": "Blockchain / Web3",
            "state": "avoid",
            "priority": None,
        }
    ]
    location = next(item for item in merged if item["preference_type"] == "location")
    assert location == {
        "preference_type": "location",
        "value": "Remote, Bengaluru",
        "state": "target",
        "priority": None,
    }


def test_merge_leaves_blank_fields_as_unknown() -> None:
    current = [{"type": "compensation", "value": None, "state": "unknown", "priority": None}]
    merged = _merge_preference_updates(current, {"compensation": ""})
    assert merged == [
        {"preference_type": "compensation", "value": None, "state": "unknown", "priority": None}
    ]


async def _reach_preferences_step(pilot) -> None:
    app = pilot.app
    app.screen.query_one("#create_workspace", Button).press()
    await pilot.pause()
    app.screen.query_one("#continue_onboarding", Button).press()
    await pilot.pause()
    app.screen.query_one("#continue", Button).press()
    await pilot.pause()
    assert isinstance(app.screen, ResumeImportScreen)
    app.screen.query_one("#skip_resume", Button).press()
    await pilot.pause()
    assert isinstance(app.screen, ProfileReviewScreen)
    app.screen.query_one("#confirm_profile", Button).press()
    await pilot.pause()
    assert isinstance(app.screen, PreferencesScreen)


def test_setting_preferences_persists_through_update_preferences(
    runtime, resume_path: Path
) -> None:
    runtime.profiles.ingest_resume("candidate-1", resume_path)
    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await _reach_preferences_step(pilot)
            app.screen.query_one("#pref_location", Input).value = "Remote, Bengaluru"
            app.screen.query_one("#pref_opportunity_type", Input).value = "internship"
            app.screen.query_one("#continue", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, SourcesScreen)
            app.screen.query_one("#skip_sources", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)

            profile = runtime.profiles.get_profile("candidate-1")
            items = {item["type"]: item for item in profile["preferences"]["items"]}
            assert items["location"]["value"] == "Remote, Bengaluru"
            assert items["opportunity_type"]["value"] == "internship"
            # Seeded role families (7 target + 1 avoid) must survive untouched.
            role_families = [
                i for i in profile["preferences"]["items"] if i["type"] == "role_family"
            ]
            assert len(role_families) == 8

    asyncio.run(scenario())


def test_preferences_skip_without_a_profile_does_not_crash(runtime) -> None:
    """No resume was imported, so there is no Candidate/profile yet --
    Continue (with blank fields) must degrade gracefully, not raise."""
    app = CairnApp(runtime, candidate_id="candidate-1", show_onboarding=True)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await _reach_preferences_step(pilot)
            app.screen.query_one("#continue", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, SourcesScreen)
            app.screen.query_one("#skip_sources", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)

    asyncio.run(scenario())
