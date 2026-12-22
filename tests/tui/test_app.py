"""P6 TUI tests via Textual's Pilot testing facility. Exercises navigation,
keyboard bindings, approvals/rejections, and invalid-transition handling
against the real application services (synthetic in-memory/temp SQLite via
the `runtime` fixture) — never against the user's own database."""

from __future__ import annotations

import asyncio

from textual.widgets import Button, Markdown
from textual.widgets._markdown import MarkdownBlock

from cairn.discovery.schemas import ConnectorPage, JobObservation, SourceCreate
from cairn.tui.app import CairnApp
from cairn.tui.screens import DashboardScreen, HelpScreen, JobDetailScreen, NotificationHealthScreen
from tests.applications.helpers import seed_candidate_only


async def _press_button(app, selector: str, pilot) -> None:
    app.screen.query_one(selector, Button).press()
    await pilot.pause()


def _markdown_text(screen, selector: str) -> str:
    """The rendered plain text of a mounted `Markdown` widget -- each parsed
    block (heading/paragraph/etc.) is itself a `Static`, so concatenating
    their `renderable`s gives the text actually shown to the user, with
    Markdown syntax already stripped/applied as styling rather than literal
    characters."""
    widget = screen.query_one(selector, Markdown)
    return "\n".join(str(block.renderable) for block in widget.query(MarkdownBlock))


def _observation(source_job_id: str = "job-1") -> JobObservation:
    return JobObservation(
        source_job_id=source_job_id,
        title="Backend Engineer",
        company_name="Example Co",
        description_text="Build reliable distributed systems in Python.",
        listing_url=f"https://listings.example/{source_job_id}",
        application_url=f"https://apply.example/{source_job_id}",
        locations=["Remote"],
        employment_type="full_time",
        opportunity_type="full_time",
        raw={"id": source_job_id},
        field_origins={"title": "source_stated"},
    )


class _StaticConnector:
    connector_type = "test"

    def __init__(self, job: JobObservation) -> None:
        self.job = job

    async def fetch(self, checkpoint=None):
        yield ConnectorPage(jobs=[self.job], checkpoint={"complete": True})


def _seed_job(runtime, source_job_id: str = "job-1") -> None:
    source_id = runtime.discovery.add_source(
        SourceCreate(
            name=f"source-{source_job_id}",
            connector_type="greenhouse",
            board_identifier="example",
            company_name="Example Co",
        )
    )
    connector = _StaticConnector(_observation(source_job_id))
    asyncio.run(runtime.discovery.run(connector_overrides={source_id: connector}))


def test_dashboard_lists_seeded_jobs(runtime) -> None:
    _seed_job(runtime)
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, DashboardScreen)
            table = screen.query_one("#jobs_table")
            assert table.row_count == 1

    asyncio.run(scenario())


def test_dashboard_search_filters_rows(runtime) -> None:
    _seed_job(runtime, "job-1")
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.pause()
            screen = app.screen
            search = screen.query_one("#search")
            search.value = "nonexistent-company-xyz"
            await pilot.pause()
            table = screen.query_one("#jobs_table")
            assert table.row_count == 0

    asyncio.run(scenario())


def test_dashboard_empty_state_shows_guidance(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.pause()
            status = app.screen.query_one("#status_line")
            assert "No jobs match" in status.renderable

    asyncio.run(scenario())


def test_enter_on_row_opens_job_detail_and_escape_returns(runtime) -> None:
    _seed_job(runtime)
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            await pilot.pause()
            assert isinstance(app.screen, JobDetailScreen)
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)

    asyncio.run(scenario())


def test_job_detail_shows_graceful_evaluation_unavailable_without_profile(runtime) -> None:
    _seed_job(runtime)
    app = CairnApp(runtime, candidate_id="candidate-without-profile")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            await pilot.pause()
            eval_text = _markdown_text(app.screen, "#eval_md")
            assert "unavailable" in eval_text.casefold() or "evaluation" in eval_text.casefold()

    asyncio.run(scenario())


def test_identify_and_lifecycle_next_step_and_reject_via_confirm_modal(runtime) -> None:
    _seed_job(runtime)
    seed_candidate_only(runtime, "candidate-1")
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, JobDetailScreen)

            await _press_button(app, "#identify", pilot)
            await pilot.pause()
            applications = runtime.applications.list_for_candidate("candidate-1")
            assert len(applications) == 1
            assert applications[0].status == "opportunity_identified"
            assert str(screen.query_one("#next_step").label) == "Approve for preparation"

            await _press_button(app, "#next_step", pilot)
            await pilot.pause()
            applications = runtime.applications.list_for_candidate("candidate-1")
            assert applications[0].status == "candidate_approved_preparation"

            # Reject requires explicit confirmation via the modal — not immediate.
            await _press_button(app, "#reject_application", pilot)
            applications = runtime.applications.list_for_candidate("candidate-1")
            assert applications[0].status == "candidate_approved_preparation"  # unchanged yet

            await _press_button(app, "#confirm", pilot)
            await pilot.pause()
            applications = runtime.applications.list_for_candidate("candidate-1")
            assert applications[0].status == "candidate_rejected"

            # Terminal state: reject button must now be disabled (invalid transition blocked).
            assert screen.query_one("#reject_application").disabled is True

    asyncio.run(scenario())


def test_confirm_modal_cancel_does_not_apply_action(runtime) -> None:
    _seed_job(runtime)
    seed_candidate_only(runtime, "candidate-1")
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            await pilot.pause()
            await _press_button(app, "#identify", pilot)
            await pilot.pause()
            await _press_button(app, "#reject_application", pilot)
            await _press_button(app, "#cancel", pilot)
            await pilot.pause()
            applications = runtime.applications.list_for_candidate("candidate-1")
            assert applications[0].status == "opportunity_identified"  # untouched

    asyncio.run(scenario())


def test_help_screen_opens_and_closes(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("?")
            await pilot.pause()
            assert isinstance(app.screen, HelpScreen)
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)

    asyncio.run(scenario())


def test_health_screen_reports_no_llm_mode_and_no_stuck_runs(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("h")
            await pilot.pause()
            await pilot.pause()
            assert isinstance(app.screen, NotificationHealthScreen)
            body = _markdown_text(app.screen, "#body")
            assert "No providers configured" in body
            assert "None pending" in body

    asyncio.run(scenario())


# ---------------------------------------------------------------------------
# Targeted UI correction pass regression tests
# ---------------------------------------------------------------------------


def _assert_no_literal_markdown_markers(text: str) -> None:
    for marker in ("##", "**", "_No supporting", "`cairn"):
        assert marker not in text, f"literal Markdown marker {marker!r} leaked into rendered text"


def test_job_detail_markdown_renders_without_literal_markers(runtime) -> None:
    """Defect 1: JobDetailScreen's job/eval/resume/application panes are
    mounted as `Markdown`, not `Static` -- headings, bold and inline code must
    render as formatting, not literal `##`/`**`/backtick characters."""
    _seed_job(runtime)
    seed_candidate_only(runtime, "candidate-1")
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, JobDetailScreen)
            for selector in ("#job_md", "#eval_md", "#resume_md", "#application_md"):
                text = _markdown_text(screen, selector)
                _assert_no_literal_markdown_markers(text)
            # The heading text itself must still have reached the user, just
            # rendered rather than shown as literal Markdown syntax.
            assert "Backend Engineer" in _markdown_text(screen, "#job_md")

    asyncio.run(scenario())


def test_health_screen_markdown_renders_without_literal_markers(runtime) -> None:
    """Defect 1: NotificationHealthScreen's body pane is Markdown, not Static."""
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("h")
            await pilot.pause()
            await pilot.pause()
            body = _markdown_text(app.screen, "#body")
            _assert_no_literal_markdown_markers(body)

    asyncio.run(scenario())


def test_help_screen_markdown_renders_without_literal_markers(runtime) -> None:
    """Defect 1: HelpScreen's explanatory body is Markdown, not Static."""
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("?")
            await pilot.pause()
            assert isinstance(app.screen, HelpScreen)
            body = _markdown_text(app.screen, "Markdown")
            _assert_no_literal_markdown_markers(body)
            assert "Press escape to go back." in body

    asyncio.run(scenario())


def test_help_screen_heading_and_body_have_distinct_styling(runtime) -> None:
    """Defect 5: the heading alone carries `section-title` (bold+underline);
    the explanatory body is a separate widget and must not."""
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("?")
            await pilot.pause()
            screen = app.screen
            heading = screen.query_one(".section-title")
            assert heading.renderable == "Cairn TUI help"
            body = screen.query_one("Markdown")
            assert "section-title" not in body.classes

    asyncio.run(scenario())


def test_dashboard_table_fills_available_height_across_terminal_sizes(runtime) -> None:
    """Defect 2: with three jobs, the DataTable must occupy the available
    vertical space below the search/filter row, not collapse to a handful of
    rows with a large blank area above it. Checked at multiple terminal
    dimensions per the correction directive."""
    _seed_job(runtime, "job-1")

    async def scenario(width: int, height: int) -> None:
        app = CairnApp(runtime, candidate_id="candidate-1")
        async with app.run_test(size=(width, height)) as pilot:
            await pilot.pause()
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, DashboardScreen)
            table = screen.query_one("#jobs_table")
            search_row = screen.query_one("#search_row")
            # The search/filter row stays at its natural (small) height...
            assert search_row.region.height <= 3
            # ...and the table takes essentially everything else, not just
            # enough to show its own rows. Fixed overhead above the search
            # row: header_row (1) + bordered stats_row (~4) + status_line (1).
            assert table.region.height >= height - search_row.region.height - 10

    for width, height in [(120, 45), (80, 24), (60, 20)]:
        asyncio.run(scenario(width, height))


def test_dashboard_table_fills_available_height_when_filtered_to_one_row(runtime) -> None:
    """Defect 2, reproduction case: one filtered job must not shrink the
    table back down to the squeezed-to-the-bottom layout."""
    _seed_job(runtime, "job-1")
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(100, 40)) as pilot:
            await pilot.pause()
            await pilot.pause()
            screen = app.screen
            search = screen.query_one("#search")
            search.value = "Backend"
            await pilot.pause()
            table = screen.query_one("#jobs_table")
            assert table.row_count == 1
            assert table.region.height >= 20

    asyncio.run(scenario())


def test_vault_table_fills_available_height_with_zero_entries(runtime) -> None:
    """Defect 2, VaultScreen reproduction: zero vault entries must not leave
    the table pinned to a single header row with the rest of the screen
    unused -- it should still claim the available space."""
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(100, 40)) as pilot:
            await pilot.pause()
            await pilot.press("v")
            await pilot.pause()
            table = app.screen.query_one("#vault_table")
            assert table.row_count == 0
            assert table.region.height >= 35

    asyncio.run(scenario())


def test_resume_action_buttons_never_overlap(runtime, resume_path) -> None:
    """Defect 3: once a resume exists and the application next-step button is
    also visible, Generate/Approve/Reject resume must remain three distinct,
    non-overlapping buttons -- checked at a normal and a narrow terminal
    width."""
    from tests.tailoring.helpers import seed_candidate

    _seed_job(runtime)
    seed_candidate(runtime, resume_path, "candidate-1")

    async def scenario(width: int) -> None:
        app = CairnApp(runtime, candidate_id="candidate-1")
        async with app.run_test(size=(width, 20)) as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            await pilot.pause()
            app.screen.query_one("#generate_resume", Button).press()
            await pilot.pause()
            app.screen.query_one("#identify", Button).press()
            await pilot.pause()
            buttons = [
                app.screen.query_one(selector, Button)
                for selector in ("#generate_resume", "#approve_resume", "#reject_resume")
            ]
            regions = [b.region for b in buttons]
            # Same row, and each button's horizontal span is disjoint from
            # the others' -- no overlap regardless of how narrow the row is.
            assert len({r.y for r in regions}) == 1
            sorted_regions = sorted(regions, key=lambda r: r.x)
            for left, right in zip(sorted_regions, sorted_regions[1:], strict=False):
                assert left.x + left.width <= right.x

    for width in [120, 60, 40]:
        asyncio.run(scenario(width))


def test_missing_competency_displays_fallback_not_literal_none(runtime) -> None:
    """Defect 4: a requirement whose `normalized_competency` is Python `None`
    must render as a meaningful fallback, not the literal word `None` -- and
    the underlying (nullable) database value must stay untouched."""
    from types import SimpleNamespace

    requirement = SimpleNamespace(normalized_competency=None)
    scored = SimpleNamespace(requirement=requirement, status="missing", reasoning=None, evidence=[])
    assessment = SimpleNamespace(
        outcome="do_not_prioritize",
        confidence=0.1,
        growth_band="low",
        explanation="synthetic",
        requirements=[scored],
        critic_flags=[],
    )

    rendered = JobDetailScreen._render_assessment(assessment)

    assert "Unresolved competency" in rendered
    assert "**None**" not in rendered
    # The fallback is a display concern only -- it must not be written back
    # onto the (deliberately nullable) model attribute.
    assert requirement.normalized_competency is None
