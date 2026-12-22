"""Screens for the Cairn TUI. Every data access and mutation goes through
`_app(self).runtime`'s application services (ApplicationService, DiscoveryService,
EvaluationService, TailoringService, LLMService, NotificationService) — no
screen here runs SQL or reimplements domain logic.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, cast

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, DataTable, Input, Label, Markdown, Rule, Select, Static

from cairn.core.exceptions import BrokeJError
from cairn.tui.settings_hub import SettingsHub

if TYPE_CHECKING:
    from cairn.tui.app import CairnApp


def _app(screen: Screen[Any]) -> CairnApp:
    return cast("CairnApp", screen.app)


_STATUS_OPTIONS = [
    ("All statuses", "__all__"),
    ("Discovered", "discovered"),
    ("Active", "active"),
    ("Potential duplicate", "potential_duplicate"),
    ("Expired", "expired"),
    ("Unavailable", "unavailable"),
    ("Archived", "archived"),
]

# Application lifecycle: current status -> (button label, service method, needs_confirmation)
_NEXT_STEP: dict[str, tuple[str, str, bool]] = {
    "opportunity_identified": ("Approve for preparation", "approve_preparation", False),
    "candidate_approved_preparation": ("Start preparation", "start_preparation", False),
    "packet_preparing": ("Mark packet ready", "mark_packet_ready", False),
    "packet_ready": ("Start review", "start_review", False),
    "candidate_reviewing": ("Approve submission", "approve_submission", False),
    "candidate_approved_submission": ("Prepare handoff manifest", "prepare_handoff", False),
    "manual_handoff_ready": (
        "Confirm submitted (I submitted this manually, outside Cairn)",
        "confirm_submitted",
        True,
    ),
}


class ConfirmModal(ModalScreen[bool]):
    """A yes/no gate for any state-changing or irreversible action. Cairn never
    auto-submits an application — this modal is the explicit human action that
    stands between a button press and a real lifecycle transition."""

    CSS = """
    ConfirmModal { align: center middle; }
    #dialog { width: 60; height: auto; border: thick $accent; padding: 1 2; }
    """

    def __init__(self, message: str) -> None:
        super().__init__()
        self.message = message

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="dialog"):
            yield Label(self.message)
            with Horizontal():
                yield Button("Confirm", id="confirm", variant="error")
                yield Button("Cancel", id="cancel", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "confirm")


class HelpScreen(Screen[None]):
    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        Binding("escape", "app.pop_screen", "Back")
    ]

    def compose(self) -> ComposeResult:
        yield Static("Cairn TUI help", classes="section-title")
        yield Markdown(
            "- Dashboard: `/` to search, `s` to cycle sort, `f` to cycle status filter, "
            "`enter` to open a job, `r` to refresh, `h` provider/daemon health, "
            "`v` candidate answer vault, `?` this screen, `q` quit.\n"
            "- Job detail: shows evaluation reasoning + evidence, resume generation/approval, "
            "application lifecycle actions, and the application's own answers.\n"
            "- No screen ever submits an application automatically. `confirm_submitted` always "
            "asks for an explicit confirmation and only records that *you* submitted it "
            "manually elsewhere.\n\n"
            "Press escape to go back."
        )


class NotificationHealthScreen(Screen[None]):
    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        Binding("escape", "app.pop_screen", "Back"),
        Binding("d", "deliver", "Deliver pending"),
        Binding("r", "refresh", "Refresh"),
    ]

    def compose(self) -> ComposeResult:
        yield Static("Provider health, daemon health, pending notifications", id="title")
        yield Markdown("Loading...", id="body")

    def on_mount(self) -> None:
        self.refresh_data()

    def action_refresh(self) -> None:
        self.refresh_data()

    def action_deliver(self) -> None:
        result = _app(self).runtime.notifications.deliver_pending()
        self.notify(f"Delivered {result['delivered']}, failed {result['failed']}")
        self.refresh_data()

    def refresh_data(self) -> None:
        runtime = _app(self).runtime
        lines = ["## LLM provider health\n"]
        providers = runtime.llm.doctor()
        if not providers:
            lines.append("_No providers configured (no-LLM mode)._\n")
        for provider in providers:
            lines.append(
                f"- **{provider.provider}** ({provider.provider_type}) — "
                f"available: {provider.available}, circuit: {provider.circuit_state}"
                + (f", error: {provider.error}" if provider.error else "")
            )
        lines.append("\n## Daemon health\n")
        health = runtime.discovery.health_report()
        lines.append(f"- Currently running: {health['currently_running']}")
        lines.append(f"- Pending retries: {health['pending_retries']}")
        lines.append(f"- Active leases: {health['active_leases']}")
        lines.append(f"- Possibly stuck runs: {health['possibly_stuck_runs']}")
        lines.append("\n## Pending notifications (press `d` to deliver)\n")
        pending = runtime.notifications.list_pending()
        if not pending:
            lines.append("_None pending._")
        for entry in pending:
            lines.append(f"- [{entry.status}] {entry.kind} (attempts: {entry.attempts})")
        self.query_one("#body", Markdown).update("\n".join(lines))


class VaultScreen(Screen[None]):
    """Candidate-level answer vault review — distinct from a single
    application's attached answers (see JobDetailScreen)."""

    CSS = """
    #vault_table { height: 1fr; }
    """
    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        Binding("escape", "app.pop_screen", "Back"),
        Binding("r", "refresh", "Refresh"),
    ]

    def compose(self) -> ComposeResult:
        yield Static("Answer vault", id="title")
        table: DataTable[str] = DataTable(id="vault_table")
        table.add_columns("Question", "Classification", "Review state", "Answer")
        yield table

    def on_mount(self) -> None:
        self.action_refresh()

    def action_refresh(self) -> None:
        table = self.query_one("#vault_table", DataTable)
        table.clear()
        entries = _app(self).runtime.applications.list_vault_answers(_app(self).candidate_id)
        for entry in entries:
            sensitivity = entry.classification
            marker = "⚠ " if sensitivity in {"sensitive", "highly_sensitive"} else ""
            answer_preview = entry.answer_text if sensitivity == "ordinary" else "<hidden>"
            table.add_row(
                entry.question_text[:60],
                f"{marker}{sensitivity}",
                entry.review_state,
                answer_preview[:40],
                key=entry.vault_entry_id,
            )

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        vault_entry_id = str(event.row_key.value)
        _app(self).runtime.applications.confirm_vault_answer(vault_entry_id)
        self.notify("Marked reviewed")
        self.action_refresh()


_ANSWER_CLASSIFICATIONS = [
    ("Ordinary", "ordinary"),
    ("Personal", "personal"),
    ("Sensitive", "sensitive"),
    ("Highly sensitive", "highly_sensitive"),
]


class AnswerEntryModal(ModalScreen[tuple[str, str, str] | None]):
    """Attach one question/answer to the current application. If a vault entry
    already exists for this question, `ApplicationService.attach_answer` reuses
    its text/classification regardless of what's typed here for the answer."""

    CSS = """
    AnswerEntryModal { align: center middle; }
    #dialog { width: 70; height: auto; border: thick $accent; padding: 1 2; }
    """

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="dialog"):
            yield Label("Attach an application answer")
            yield Input(placeholder="Question", id="answer_question")
            yield Input(placeholder="Answer", id="answer_text")
            yield Select(_ANSWER_CLASSIFICATIONS, value="ordinary", id="answer_classification")
            with Horizontal():
                yield Button("Attach", id="submit", variant="success")
                yield Button("Cancel", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id != "submit":
            self.dismiss(None)
            return
        question = self.query_one("#answer_question", Input).value.strip()
        answer = self.query_one("#answer_text", Input).value.strip()
        classification = str(self.query_one("#answer_classification", Select).value)
        if not question or not answer:
            self.notify("Question and answer are both required", severity="error")
            return
        self.dismiss((question, answer, classification))


class AnswerReviewModal(ModalScreen[None]):
    """Per-application review gate for sensitive/personal answers --
    `ApplicationService.prepare_handoff` refuses to export while any of these
    remain unreviewed. Select a row to confirm it."""

    CSS = """
    #review_table { height: 1fr; }
    """

    def __init__(self, application_id: str) -> None:
        super().__init__()
        self._application_id = application_id

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="dialog"):
            yield Static("Review sensitive/personal answers before handoff")
            table: DataTable[str] = DataTable(id="review_table", cursor_type="row")
            table.add_columns("Question", "Classification", "Answer")
            yield table
            yield Button("Close", id="close")

    def on_mount(self) -> None:
        self.query_one("#review_table", DataTable).focus()
        self._refresh()

    def _refresh(self) -> None:
        table = self.query_one("#review_table", DataTable)
        table.clear()
        answers = _app(self).runtime.applications.list_answers(self._application_id)
        unreviewed = [a for a in answers if a.review_state != "confirmed"]
        for answer in unreviewed:
            table.add_row(
                answer.question_text[:60],
                answer.classification,
                answer.answer_text[:40],
                key=answer.answer_id,
            )
        if not unreviewed:
            self.notify("All answers reviewed")

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        answer_id = str(event.row_key.value)
        _app(self).runtime.applications.review_answer(answer_id)
        self.notify("Marked reviewed")
        self._refresh()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close":
            self.dismiss(None)


class DashboardScreen(Screen[None]):
    # Horizontal's own default CSS is `height: 1fr`, which -- meant for filling
    # a flexible main area -- instead swallows all the screen's remaining
    # vertical space ahead of the DataTable when used for a one-line search/
    # filter row. Pin the row to its natural height and give the table the
    # `1fr` so it fills what's left instead of collapsing to just its own rows.
    CSS = """
    #header_row { height: auto; }
    #header_title { color: $accent; text-style: bold; }
    #header_tagline { color: $text-muted; }
    #stats_row { height: auto; margin-bottom: 1; }
    .stat_tile {
        width: 1fr; height: auto; border: round $border; padding: 0 2; margin-right: 1;
    }
    .stat_value { text-style: bold; color: $accent; }
    .stat_label { color: $text-muted; }
    #search_row { height: auto; }
    #jobs_table { height: 1fr; }
    """
    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        Binding("/", "focus_search", "Search"),
        Binding("f", "cycle_filter", "Filter status"),
        Binding("s", "cycle_sort", "Sort"),
        Binding("r", "refresh", "Refresh"),
        Binding("h", "open_health", "Health"),
        Binding("v", "open_vault", "Vault"),
        Binding("t", "open_settings", "Settings"),
        Binding("?", "open_help", "Help"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._all_jobs: list[dict[str, Any]] = []
        self._status_filter = "__all__"
        self._sort_fields = ["first_seen_at", "title", "company"]
        self._sort_index = 0

    def compose(self) -> ComposeResult:
        with Horizontal(id="header_row"):
            yield Static("CAIRN", id="header_title")
            yield Static("your next foothold", id="header_tagline")
        with Horizontal(id="stats_row"):
            with Vertical(classes="stat_tile"):
                yield Static("0", classes="stat_value", id="stat_discovered")
                yield Static("Discovered", classes="stat_label")
            with Vertical(classes="stat_tile"):
                yield Static("0", classes="stat_value", id="stat_active")
                yield Static("Active", classes="stat_label")
            with Vertical(classes="stat_tile"):
                yield Static("0", classes="stat_value", id="stat_applications")
                yield Static("Applications", classes="stat_label")
        with Horizontal(id="search_row"):
            yield Input(placeholder="Search title or company...", id="search")
            yield Select(_STATUS_OPTIONS, value="__all__", id="status_filter")
        yield Static("", id="status_line")
        table: DataTable[str] = DataTable(id="jobs_table", cursor_type="row")
        table.add_columns("Title", "Company", "Status", "Opportunity", "First seen")
        yield table

    def on_mount(self) -> None:
        self.query_one("#jobs_table", DataTable).focus()
        self.action_refresh()

    def action_focus_search(self) -> None:
        self.query_one("#search", Input).focus()

    def action_open_help(self) -> None:
        self.app.push_screen(HelpScreen())

    def action_open_health(self) -> None:
        self.app.push_screen(NotificationHealthScreen())

    def action_open_vault(self) -> None:
        self.app.push_screen(VaultScreen())

    def action_open_settings(self) -> None:
        self.app.push_screen(SettingsHub())

    def action_cycle_filter(self) -> None:
        values = [value for _, value in _STATUS_OPTIONS]
        next_index = (values.index(self._status_filter) + 1) % len(values)
        self._status_filter = values[next_index]
        self.query_one("#status_filter", Select).value = self._status_filter
        self.action_refresh()

    def action_cycle_sort(self) -> None:
        self._sort_index = (self._sort_index + 1) % len(self._sort_fields)
        self._render_rows()
        self.query_one("#status_line", Static).update(
            f"Sorted by {self._sort_fields[self._sort_index]}"
        )

    def action_refresh(self) -> None:
        self.query_one("#status_line", Static).update("Loading jobs...")
        self.run_worker(self._load_jobs, thread=True)

    def _load_jobs(self) -> None:
        status = None if self._status_filter == "__all__" else self._status_filter
        runtime = _app(self).runtime
        try:
            jobs = runtime.discovery.list_jobs(status=status, limit=200)
            all_jobs = jobs if status is None else runtime.discovery.list_jobs(limit=500)
            applications = runtime.applications.list_for_candidate(_app(self).candidate_id)
        except BrokeJError as exc:
            self.app.call_from_thread(self._show_error, str(exc))
            return
        self.app.call_from_thread(self._apply_jobs, jobs, all_jobs, applications)

    def _apply_jobs(
        self, jobs: list[dict[str, Any]], all_jobs: list[dict[str, Any]], applications: list[Any]
    ) -> None:
        self._all_jobs = jobs
        self._render_rows()
        self.query_one("#stat_discovered", Static).update(str(len(all_jobs)))
        active_count = sum(1 for job in all_jobs if job["status"] == "active")
        self.query_one("#stat_active", Static).update(str(active_count))
        self.query_one("#stat_applications", Static).update(str(len(applications)))

    def _show_error(self, message: str) -> None:
        self.query_one("#status_line", Static).update(f"[red]Error: {message}[/red]")

    def _render_rows(self) -> None:
        table = self.query_one("#jobs_table", DataTable)
        table.clear()
        search = self.query_one("#search", Input).value.strip().casefold()
        jobs = self._all_jobs
        if search:
            jobs = [
                job
                for job in jobs
                if search in job["title"].casefold() or search in job["company"].casefold()
            ]
        sort_field = self._sort_fields[self._sort_index]
        jobs = sorted(jobs, key=lambda job: str(job.get(sort_field) or ""), reverse=True)
        if not jobs:
            self.query_one("#status_line", Static).update(
                "No jobs match. Run `cairn discovery run` to discover jobs."
            )
            return
        self.query_one("#status_line", Static).update(f"{len(jobs)} job(s)")
        for job in jobs:
            table.add_row(
                job["title"],
                job["company"],
                job["status"],
                job["opportunity_type"],
                str(job["first_seen_at"])[:10],
                key=job["id"],
            )

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "search":
            self._render_rows()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "status_filter":
            self._status_filter = str(event.value)
            self.action_refresh()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        job_id = str(event.row_key.value)
        self.app.push_screen(JobDetailScreen(job_id))


class JobDetailScreen(Screen[None]):
    # Horizontal's own default CSS is `height: 1fr`. Inside a VerticalScroll
    # whose content exceeds the viewport, two `1fr` button rows compete for a
    # share of the (smaller) visible area rather than their own natural
    # height, which is what squashed them into an overlapping sliver. Pin
    # each row to its buttons' natural height instead. `overflow-x: auto`
    # keeps a narrow terminal from clipping or overlapping the three buttons
    # -- it scrolls the row horizontally instead.
    CSS = """
    #resume_actions { height: auto; overflow-x: auto; }
    #application_actions { height: auto; overflow-x: auto; }
    #answer_actions { height: auto; overflow-x: auto; }
    Rule { color: $border; margin: 1 0; }
    """
    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        Binding("escape", "app.pop_screen", "Back"),
        Binding("r", "refresh", "Refresh"),
    ]

    def __init__(self, job_id: str) -> None:
        super().__init__()
        self.job_id = job_id
        self._application_id: str | None = None
        self._resume_id: str | None = None

    def compose(self) -> ComposeResult:
        with VerticalScroll():
            yield Markdown("Loading job...", id="job_md")
            yield Markdown("", id="eval_md")
            yield Rule()
            yield Markdown("", id="resume_md")
            with Horizontal(id="resume_actions"):
                yield Button("Generate resume", id="generate_resume")
                yield Button("Approve resume", id="approve_resume")
                yield Button("Reject resume", id="reject_resume", variant="error")
            yield Rule()
            yield Markdown("", id="application_md")
            with Horizontal(id="application_actions"):
                yield Button("Identify application", id="identify")
                yield Button("", id="next_step")
                yield Button("Reject application", id="reject_application", variant="error")
            yield Rule()
            yield Markdown("", id="answers_md")
            with Horizontal(id="answer_actions"):
                yield Button("Attach answer", id="attach_answer")
                yield Button("Review sensitive answers", id="review_answers")

    def on_mount(self) -> None:
        self.action_refresh()

    def action_refresh(self) -> None:
        self.run_worker(self._load, thread=True)

    def _load(self) -> None:
        runtime = _app(self).runtime
        candidate_id = _app(self).candidate_id
        try:
            job = runtime.discovery.get_job(self.job_id)
        except BrokeJError as exc:
            self.app.call_from_thread(
                self.query_one("#job_md", Markdown).update, f"**Error loading job:** {exc}"
            )
            return

        job_text = (
            f"## {job['title']} — {job['company']}\n\n"
            f"Status: {job['status']} · {job['work_arrangement']} · {job['employment_type']}\n\n"
            f"Locations: {', '.join(job['locations']) or 'unspecified'}\n\n"
            f"{job.get('description', '')[:2000]}"
        )
        self.app.call_from_thread(self.query_one("#job_md", Markdown).update, job_text)

        try:
            assessment = runtime.evaluation.assess(candidate_id, self.job_id)
            eval_text = self._render_assessment(assessment)
        except BrokeJError as exc:
            eval_text = f"**Evaluation unavailable:** {exc}"
        self.app.call_from_thread(self.query_one("#eval_md", Markdown).update, eval_text)

        all_resumes = runtime.tailoring.list_for_candidate(candidate_id)
        resumes = [r for r in all_resumes if r.job_id == self.job_id]
        resume = resumes[-1] if resumes else None
        self._resume_id = resume.resume_id if resume else None
        resume_text = self._render_resume(resume)
        self.app.call_from_thread(self.query_one("#resume_md", Markdown).update, resume_text)

        all_applications = runtime.applications.list_for_candidate(candidate_id)
        applications = [a for a in all_applications if a.job_id == self.job_id]
        application = applications[-1] if applications else None
        self._application_id = application.application_id if application else None
        answers = (
            runtime.applications.list_answers(application.application_id) if application else []
        )
        app_text, answers_text = self._render_application(application, answers)
        self.app.call_from_thread(self.query_one("#application_md", Markdown).update, app_text)
        self.app.call_from_thread(self.query_one("#answers_md", Markdown).update, answers_text)
        self.app.call_from_thread(self._sync_buttons, application)

    def _sync_buttons(self, application: Any) -> None:
        next_button = self.query_one("#next_step", Button)
        if application is None:
            next_button.label = "—"
            next_button.disabled = True
            self.query_one("#identify", Button).disabled = False
            self.query_one("#reject_application", Button).disabled = True
            return
        self.query_one("#identify", Button).disabled = True
        step = _NEXT_STEP.get(application.status)
        if step:
            next_button.label = step[0]
            next_button.disabled = False
        else:
            next_button.label = f"(no next step from {application.status})"
            next_button.disabled = True
        self.query_one("#reject_application", Button).disabled = application.status in {
            "submitted",
            "outcome_recorded",
            "candidate_rejected",
        }

    @staticmethod
    def _render_assessment(assessment: Any) -> str:
        lines = [
            f"## Evaluation: {assessment.outcome}\n",
            f"Confidence: {assessment.confidence:.2f} · Growth band: {assessment.growth_band}\n",
            f"\n{assessment.explanation}\n",
            "\n### Requirements\n",
        ]
        for req in assessment.requirements:
            competency = req.requirement.normalized_competency or "Unresolved competency"
            lines.append(f"- **{competency}** — {req.status}")
            if req.reasoning:
                lines.append(f"  _{req.reasoning}_")
            for evidence in req.evidence:
                lines.append(
                    f"  - evidence [{evidence.verification_status}]: "
                    f"{evidence.supporting_description[:140]}"
                )
        if assessment.critic_flags:
            lines.append("\n### Flags\n" + ", ".join(assessment.critic_flags))
        return "\n".join(lines)

    @staticmethod
    def _render_resume(resume: Any) -> str:
        if resume is None:
            return "## Resume\n\n_No tailored resume generated for this job yet._"
        report = resume.change_report
        lines = [
            f"## Resume — {resume.approval_status}\n",
            f"Compilation: {resume.compilation.status}\n",
            f"Requirements addressed: {report.requirements_addressed}, "
            f"missing: {report.requirements_missing}\n",
        ]
        if report.unsupported_claims:
            lines.append(f"**Unsupported claims rejected:** {', '.join(report.unsupported_claims)}")
        if resume.compilation.pdf_path:
            lines.append(f"\nPDF: {resume.compilation.pdf_path}")
        lines.append("\n### Original vs. tailored\n")
        lines.append(f"- Included from profile: {len(report.entities_included)} item(s)")
        lines.append(f"- Excluded from profile: {len(report.entities_excluded)} item(s)")
        for entity in report.entities_excluded:
            label = entity.get("title") or entity.get("name") or str(entity)
            lines.append(f"  - _excluded:_ {label}")
        lines.append(f"\nProvenance: derivation_record={resume.derivation_record_id or 'n/a'}")
        return "\n".join(lines)

    @staticmethod
    def _render_application(application: Any, answers: list[Any] | None = None) -> tuple[str, str]:
        if application is None:
            return "## Application\n\n_Not yet identified._", ""
        lines = [
            f"## Application — {application.status}\n",
            f"Provenance: application_id={application.application_id}, "
            f"tailored_resume_id={application.tailored_resume_id or 'n/a'}\n",
            "\n### History\n",
        ]
        for event in application.history:
            lines.append(f"- {event.created_at}: {event.old_status} → {event.new_status}")
        answers_lines = ["## Application answers\n"]
        answers = answers or []
        if not answers:
            answers_lines.append("_No answers attached yet._")
        for answer in answers:
            marker = "⚠ " if answer.classification != "ordinary" else ""
            answers_lines.append(
                f"- {marker}**{answer.question_text}** "
                f"[{answer.classification}, {answer.review_state}]"
            )
        return "\n".join(lines), "\n".join(answers_lines)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        runtime = _app(self).runtime
        candidate_id = _app(self).candidate_id
        button_id = event.button.id
        if button_id == "generate_resume":
            runtime.tailoring.generate(candidate_id, self.job_id)
            self.notify("Resume generated")
            self.action_refresh()
        elif button_id == "approve_resume" and self._resume_id:
            runtime.tailoring.approve(self._resume_id)
            self.notify("Resume approved")
            self.action_refresh()
        elif button_id == "reject_resume" and self._resume_id:
            runtime.tailoring.reject(self._resume_id, reason="rejected via TUI")
            self.notify("Resume rejected")
            self.action_refresh()
        elif button_id == "identify":
            runtime.applications.identify(candidate_id, self.job_id)
            self.notify("Application identified")
            self.action_refresh()
        elif button_id == "reject_application" and self._application_id:
            self.app.push_screen(
                ConfirmModal("Reject this application?"), self._handle_reject_confirm
            )
        elif button_id == "next_step" and self._application_id:
            self._run_next_step()
        elif button_id == "attach_answer" and self._application_id:
            self.app.push_screen(AnswerEntryModal(), self._handle_answer_entry)
        elif button_id == "review_answers" and self._application_id:
            self.app.push_screen(
                AnswerReviewModal(self._application_id), lambda _: self.action_refresh()
            )

    def _handle_answer_entry(self, result: tuple[str, str, str] | None) -> None:
        if result is None or not self._application_id:
            return
        question, answer, classification = result
        runtime = _app(self).runtime
        try:
            runtime.applications.attach_answer(
                self._application_id, question, answer, classification=classification
            )
        except BrokeJError as exc:
            self.notify(f"Could not attach answer: {exc}", severity="error")
            return
        self.notify("Answer attached")
        self.action_refresh()

    def _handle_reject_confirm(self, confirmed: bool | None) -> None:
        if confirmed and self._application_id:
            _app(self).runtime.applications.reject(self._application_id, reason="rejected via TUI")
            self.notify("Application rejected")
            self.action_refresh()

    def _run_next_step(self) -> None:
        if self._application_id is None:
            return
        runtime = _app(self).runtime
        application = runtime.applications.get(self._application_id)
        step = _NEXT_STEP.get(application.status)
        if step is None:
            return
        _, method_name, needs_confirmation = step
        if needs_confirmation:
            self.app.push_screen(
                ConfirmModal(f"Confirm: {step[0]}?"),
                lambda confirmed: self._apply_next_step(method_name, confirmed),
            )
        else:
            self._apply_next_step(method_name, True)

    def _apply_next_step(self, method_name: str, confirmed: bool | None) -> None:
        if not confirmed:
            return
        runtime = _app(self).runtime
        method = getattr(runtime.applications, method_name)
        try:
            if method_name == "start_preparation":
                method(self._application_id, tailored_resume_id=self._resume_id)
            else:
                method(self._application_id)
        except (BrokeJError, ValueError) as exc:
            self.notify(str(exc), severity="error")
            return
        self.notify(f"Applied: {method_name}")
        self.action_refresh()
