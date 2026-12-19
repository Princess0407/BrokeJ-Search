"""Stage 10: P5 tailoring's application-preparation half -- attaching and
reviewing per-application answers, and the `prepare_handoff` safety guard
(it refuses to export while a sensitive/personal answer is unreviewed) must
surface as a friendly notification in the TUI, not an uncaught crash."""

from __future__ import annotations

import asyncio

from textual.widgets import Button, Input, Markdown, Select
from textual.widgets._markdown import MarkdownBlock

from cairn.tui.app import CairnApp
from cairn.tui.screens import AnswerEntryModal, AnswerReviewModal, JobDetailScreen
from tests.tailoring.helpers import seed_candidate, seed_job


def _markdown_text(screen, selector: str) -> str:
    widget = screen.query_one(selector, Markdown)
    return "\n".join(str(block.renderable) for block in widget.query(MarkdownBlock))


def _identify_application(runtime, candidate_id: str = "candidate-1") -> str:
    job_id = seed_job(runtime)
    result = runtime.applications.identify(candidate_id, job_id)
    return result.application_id


def test_attach_answer_shows_up_in_application_answers(runtime, resume_path) -> None:
    seed_candidate(runtime, resume_path, "candidate-1")
    _identify_application(runtime)
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, JobDetailScreen)

            app.screen.query_one("#attach_answer", Button).press()
            await pilot.pause()
            modal = app.screen
            assert isinstance(modal, AnswerEntryModal)
            modal.query_one("#answer_question", Input).value = "Do you require sponsorship?"
            modal.query_one("#answer_text", Input).value = "No"
            modal.query_one("#answer_classification", Select).value = "sensitive"
            modal.query_one("#submit", Button).press()
            await pilot.pause()

            assert isinstance(app.screen, JobDetailScreen)
            answers_text = _markdown_text(app.screen, "#answers_md")
            assert "Do you require sponsorship?" in answers_text
            assert "sensitive" in answers_text
            assert "unreviewed" in answers_text

    asyncio.run(scenario())


def test_review_answers_modal_confirms_and_unblocks_handoff(runtime, resume_path) -> None:
    seed_candidate(runtime, resume_path, "candidate-1")
    application_id = _identify_application(runtime)
    runtime.applications.attach_answer(
        application_id, "Do you require sponsorship?", "No", classification="sensitive"
    )

    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert isinstance(app.screen, JobDetailScreen)
            assert app.screen._application_id == application_id

            app.screen.query_one("#review_answers", Button).press()
            await pilot.pause()
            modal = app.screen
            assert isinstance(modal, AnswerReviewModal)
            table = modal.query_one("#review_table")
            assert table.row_count == 1
            table.cursor_coordinate = (0, 0)
            await pilot.press("enter")
            await pilot.pause()
            assert table.row_count == 0

            modal.query_one("#close", Button).press()
            await pilot.pause()
            assert isinstance(app.screen, JobDetailScreen)

    asyncio.run(scenario())

    answers = runtime.applications.list_answers(application_id)
    assert all(a.review_state == "confirmed" for a in answers)


def test_prepare_handoff_with_unreviewed_sensitive_answer_notifies_instead_of_crashing(
    runtime, resume_path
) -> None:
    """Drive the application lifecycle up to the `prepare_handoff` step with an
    unreviewed sensitive answer attached -- `ApplicationService.prepare_handoff`
    raises ValueError for exactly this case; the screen must catch it."""
    seed_candidate(runtime, resume_path, "candidate-1")
    application_id = _identify_application(runtime)
    runtime.applications.attach_answer(
        application_id, "Do you require sponsorship?", "No", classification="sensitive"
    )
    runtime.applications.approve_preparation(application_id)
    runtime.applications.start_preparation(application_id)
    runtime.applications.mark_packet_ready(application_id)
    runtime.applications.start_review(application_id)
    runtime.applications.approve_submission(application_id)

    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, JobDetailScreen)

            app.screen.query_one("#next_step", Button).press()
            await pilot.pause()
            # No crash -- the screen is still alive and showing the same status.
            assert isinstance(app.screen, JobDetailScreen)

    asyncio.run(scenario())

    result = runtime.applications.get(application_id)
    assert result.status == "candidate_approved_submission"

    runtime.applications.review_answer(
        runtime.applications.list_answers(application_id)[0].answer_id
    )
    manifest_result = runtime.applications.prepare_handoff(application_id)
    assert manifest_result.export_path is not None
