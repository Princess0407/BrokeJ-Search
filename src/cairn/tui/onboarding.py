"""First-run onboarding screens, pushed in sequence ahead of the dashboard
when the local workspace hasn't completed onboarding yet. Each step only
touches the local workspace config or real application services — never new
business logic. Screens are added here incrementally, one per implementation
stage; `WorkspaceConfig.onboarding_step` records progress so an interrupted
onboarding resumes at the right step rather than restarting.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, Input, Select, Static

from cairn.core.exceptions import BrokeJError, NotFoundError
from cairn.tui.file_picker import FilePickerScreen
from cairn.tui.onboarding_frame import STEP_ORDER, StepIndicator
from cairn.tui.settings_screen import SettingsScreen
from cairn.tui.workspace import ProviderEntry, load_workspace_config, save_workspace_config

if TYPE_CHECKING:
    from cairn.tui.app import CairnApp


def _app(screen: Screen[Any]) -> CairnApp:
    return cast("CairnApp", screen.app)


class WelcomeScreen(Screen[None]):
    """Onboarding step 1: create a local workspace — no account, no sign-in."""

    DEFAULT_CSS = """
    WelcomeScreen { align: center middle; }
    #welcome-panel {
        width: 70; height: auto; border: round $border; padding: 1 2; background: $surface;
    }
    #welcome-title { text-style: bold; color: $accent; }
    """

    def __init__(self, on_done: Callable[[], None]) -> None:
        super().__init__()
        self._on_done = on_done

    def compose(self) -> ComposeResult:
        yield StepIndicator("welcome")
        with Vertical(id="welcome-panel"):
            # No tagline here: the splash screen immediately before this one
            # already settles on "your next foothold" -- repeating it here
            # would show the same line twice in a row.
            yield Static("Welcome to Cairn", id="welcome-title")
            yield Static(
                "- Find relevant opportunities\n"
                "- Tailor your resume with evidence\n"
                "- Prepare and manage applications\n\n"
                "Everything stays on this device by default. No account, no sign-in."
            )
            yield Button("Create local workspace →", id="create_workspace", variant="success")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "create_workspace":
            self._on_done()


_PROVIDER_MODES = [
    ("No-LLM mode (default, no key required)", "none"),
    ("Local model (Ollama, LM Studio, llama.cpp, ...)", "local"),
    ("Hosted provider (OpenAI-compatible API)", "hosted"),
]


class ProviderScreen(Screen[None]):
    """Onboarding step 3: AI provider configuration. No-LLM mode is the
    default and needs nothing from the candidate; local/hosted are both
    fully optional and skippable at any time via "Continue" with mode left
    at "No-LLM mode"."""

    DEFAULT_CSS = """
    ProviderScreen { align: center middle; }
    #provider-panel {
        width: 70; height: auto; border: round $border; padding: 1 2; background: $surface;
    }
    #provider-title { text-style: bold; color: $accent; }
    .field-group { height: auto; margin-top: 1; }
    #test_result { color: $text-muted; margin-top: 1; }
    """

    def __init__(self, on_done: Callable[[], None]) -> None:
        super().__init__()
        self._on_done = on_done

    def compose(self) -> ComposeResult:
        yield StepIndicator("provider")
        with Vertical(id="provider-panel"):
            yield Static("Configure AI providers", id="provider-title")
            yield Static(
                "Optional. No key is required to use Cairn — discovery, evaluation, and "
                "application preparation all work fully in No-LLM mode."
            )
            yield Select(_PROVIDER_MODES, value="none", id="mode_select")
            with Vertical(id="local_fields", classes="field-group"):
                yield Input(
                    placeholder="Base URL, e.g. http://localhost:11434/v1", id="local_base_url"
                )
                yield Input(placeholder="Model name", id="local_model")
            with Vertical(id="hosted_fields", classes="field-group"):
                yield Input(placeholder="Provider name, e.g. openai", id="hosted_name")
                yield Input(placeholder="Base URL", id="hosted_base_url")
                yield Input(placeholder="Model name", id="hosted_model")
                yield Input(placeholder="API key", password=True, id="hosted_api_key")
            yield Static("", id="test_result")
            with Horizontal():
                yield Button("Test connection", id="test_connection")
                yield Button("Continue →", id="continue", variant="success")

    def on_mount(self) -> None:
        self._sync_field_visibility()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "mode_select":
            self._sync_field_visibility()

    def _mode(self) -> str:
        return str(self.query_one("#mode_select", Select).value)

    def _sync_field_visibility(self) -> None:
        mode = self._mode()
        self.query_one("#local_fields", Vertical).display = mode == "local"
        self.query_one("#hosted_fields", Vertical).display = mode == "hosted"

    def _configure_from_fields(self) -> str | None:
        """Applies the currently-entered fields to the live `LLMService` for
        the selected mode. Returns the provider name just configured, or
        None for No-LLM mode (nothing to configure)."""
        app = _app(self)
        mode = self._mode()
        if mode == "local":
            base_url = self.query_one("#local_base_url", Input).value.strip()
            model = self.query_one("#local_model", Input).value.strip()
            app.runtime.llm.configure_local_provider(base_url=base_url, model=model)
            return "local"
        if mode == "hosted":
            name = self.query_one("#hosted_name", Input).value.strip()
            base_url = self.query_one("#hosted_base_url", Input).value.strip()
            model = self.query_one("#hosted_model", Input).value.strip()
            api_key = self.query_one("#hosted_api_key", Input).value
            app.runtime.llm.configure_hosted_provider(
                name=name, base_url=base_url, model=model, api_key=api_key
            )
            return name
        return None

    def on_button_pressed(self, event: Button.Pressed) -> None:
        app = _app(self)
        if event.button.id == "test_connection":
            if self._mode() == "none":
                self.query_one("#test_result", Static).update(
                    "No-LLM mode needs no connection test."
                )
                return
            try:
                name = self._configure_from_fields()
                assert name is not None
                health = app.runtime.llm.test_connectivity(name)
            except BrokeJError as exc:
                self.query_one("#test_result", Static).update(f"Failed: {exc}")
                return
            status = "reachable" if health.available else f"unreachable ({health.error})"
            self.query_one("#test_result", Static).update(f"{name}: {status}")
            return

        if event.button.id == "continue":
            mode = self._mode()
            try:
                name = self._configure_from_fields()
            except BrokeJError as exc:
                self.query_one("#test_result", Static).update(f"Failed: {exc}")
                return

            config = load_workspace_config(app.runtime.settings)
            if mode == "local" and name:
                base_url = self.query_one("#local_base_url", Input).value.strip()
                model = self.query_one("#local_model", Input).value.strip()
                config.llm_providers = [p for p in config.llm_providers if p.name != "local"]
                config.llm_providers.append(
                    ProviderEntry(kind="local", name="local", base_url=base_url, model=model)
                )
            elif mode == "hosted" and name:
                base_url = self.query_one("#hosted_base_url", Input).value.strip()
                model = self.query_one("#hosted_model", Input).value.strip()
                config.llm_providers = [p for p in config.llm_providers if p.name != name]
                config.llm_providers.append(
                    ProviderEntry(kind="hosted", name=name, base_url=base_url, model=model)
                )
                # The candidate choosing to configure and continue with a
                # hosted provider *is* the explicit consent action — distinct
                # from merely having a key stored (never blanket consent).
                app.runtime.llm.grant_consent(name)
            save_workspace_config(app.runtime.settings, config)
            self._on_done()


class ResumeImportScreen(Screen[None]):
    """Onboarding step 4: pick and parse a resume file — PDF only, since
    that is the only format `ProfileService` actually parses today (verified
    against `src/cairn/profile/extraction.py` — no DOCX/LaTeX extractor
    exists, so none is advertised here). Review of what was extracted is a
    separate step (`ProfileReviewScreen`, step 5) — this screen's only job is
    getting a parsed profile on disk, or skipping entirely."""

    DEFAULT_CSS = """
    ResumeImportScreen { align: center middle; }
    #resume-panel {
        width: 80; height: auto; max-height: 90%; border: round $border; padding: 1 2;
        background: $surface;
    }
    #resume-title { text-style: bold; color: $accent; }
    #resume-error { color: $error; margin-top: 1; }
    """

    def __init__(self, on_done: Callable[[], None]) -> None:
        super().__init__()
        self._on_done = on_done

    def compose(self) -> ComposeResult:
        yield StepIndicator("resume")
        with Vertical(id="resume-panel"):
            yield Static("Import your resume", id="resume-title")
            yield Static(
                "PDF only, for now — parsing for other formats isn't built yet. "
                "Your original file is never moved or modified."
            )
            yield Static("", id="resume-error")
            with Horizontal():
                yield Button("Choose file…", id="choose_file", variant="success")
                yield Button("Skip for now", id="skip_resume")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        app = _app(self)
        if event.button.id == "choose_file":
            app.push_screen(
                FilePickerScreen(
                    start_dir=Path.home(),
                    extensions={".pdf"},
                    on_selected=self._on_file_selected,
                    on_cancel=self._cancel_picker,
                    title="Select your resume (PDF)",
                )
            )
        elif event.button.id == "skip_resume":
            self._on_done()

    def _cancel_picker(self) -> None:
        _app(self).pop_screen()

    def _on_file_selected(self, path: Path) -> None:
        app = _app(self)
        app.pop_screen()  # back from the file picker to this screen
        try:
            app.runtime.profiles.ingest_resume(app.candidate_id, path)
        except BrokeJError as exc:
            self.query_one("#resume-error", Static).update(f"Could not import: {exc}")
            return
        self.query_one("#resume-error", Static).update("")
        self._on_done()


class ProfileReviewScreen(Screen[None]):
    """Onboarding step 5: review the profile `ResumeImportScreen` just
    parsed (or, if that step was skipped, say so plainly rather than showing
    an empty/fabricated review) before continuing. "Re-import a different
    file" goes back to step 4 without losing the dispatcher's place in the
    sequence."""

    DEFAULT_CSS = """
    ProfileReviewScreen { align: center middle; }
    #review-panel {
        width: 80; height: auto; max-height: 90%; border: round $border; padding: 1 2;
        background: $surface;
    }
    #review-title { text-style: bold; color: $accent; }
    #review-summary { color: $text-primary; margin-top: 1; }
    """

    def __init__(self, on_done: Callable[[], None], on_reimport: Callable[[], None]) -> None:
        super().__init__()
        self._on_done = on_done
        self._on_reimport = on_reimport

    def compose(self) -> ComposeResult:
        yield StepIndicator("profile_review")
        with Vertical(id="review-panel"):
            yield Static("Resume parsed", id="review-title")
            yield Static("", id="review-summary")
            with Horizontal():
                yield Button("Confirm & continue →", id="confirm_profile", variant="success")
                yield Button("Re-import a different file", id="reimport")

    def on_mount(self) -> None:
        app = _app(self)
        try:
            profile = app.runtime.profiles.get_profile(app.candidate_id)
        except NotFoundError:
            self.query_one("#review-title", Static).update("No resume imported")
            self.query_one("#review-summary", Static).update(
                "You can import one later from Settings → Resume & Tailoring."
            )
            self.query_one("#reimport", Button).display = False
            return
        self.query_one("#review-summary", Static).update(_summarize_profile(profile))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "confirm_profile":
            self._on_done()
        elif event.button.id == "reimport":
            self._on_reimport()


def _summarize_profile(profile: dict[str, Any]) -> str:
    """A plain review summary of what was extracted — counts and anything
    that still needs candidate confirmation, never fabricated detail.
    Per-field editing of extracted entities isn't built yet (ProfileService
    has no entity-correction API); the candidate reviews this summary and
    either accepts it or re-imports a different file."""
    counts: dict[str, int] = {}
    unverified = 0
    for entity in profile["entities"]:
        counts[entity["type"]] = counts.get(entity["type"], 0) + 1
        if entity["verification_status"] == "unverified":
            unverified += 1
    lines = ["Resume parsed — review before continuing:"]
    for entity_type, count in sorted(counts.items()):
        lines.append(f"- {entity_type.replace('_', ' ').title()}: {count}")
    lines.append(f"- Skills identified: {len(profile['skills'])}")
    if unverified:
        lines.append(f"- {unverified} item(s) are unverified and need your review later")
    return "\n".join(lines)


# Each of these preference types is seeded exactly once (see
# `ProfileService.UNKNOWN_PREFERENCES`), so editing them by type-name is safe.
# Multi-valued types the profile already seeds a curated list for -- role
# families, excluded categories -- are deliberately left untouched here; the
# onboarding screen only ever edits these five single-valued ones.
_EDITABLE_PREFERENCE_TYPES: list[tuple[str, str]] = [
    ("location", "Location"),
    ("work_arrangement", "Remote / hybrid / on-site"),
    ("experience_requirement", "Experience level"),
    ("opportunity_type", "Internship / full-time"),
    ("compensation", "Compensation (optional)"),
]


def _merge_preference_updates(
    current_items: list[dict[str, Any]], updates: dict[str, str]
) -> list[dict[str, Any]]:
    """Replaces only the given single-valued preference types; every other
    item (including multi-valued ones like `role_family`) passes through
    unchanged, since `update_preferences` replaces the whole set wholesale."""
    kept = [
        {
            "preference_type": item["type"],
            "value": item["value"],
            "state": item["state"],
            "priority": item.get("priority"),
        }
        for item in current_items
        if item["type"] not in updates
    ]
    for preference_type, value in updates.items():
        kept.append(
            {
                "preference_type": preference_type,
                "value": value or None,
                "state": "target" if value else "unknown",
                "priority": None,
            }
        )
    return kept


class PreferencesScreen(Screen[None]):
    """Onboarding step 6: job preferences. Fully optional/skippable — a
    blank field just stays "unknown", matching how `ProfileService` already
    seeds these types. If no profile exists yet (resume import was skipped),
    there is nothing to attach preferences to, so Continue just advances."""

    DEFAULT_CSS = """
    PreferencesScreen { align: center middle; }
    #preferences-panel {
        width: 70; height: auto; border: round $border; padding: 1 2; background: $surface;
    }
    #preferences-title { text-style: bold; color: $accent; }
    .field-row { height: auto; margin-top: 1; }
    .field-label { width: 28; color: $text-muted; }
    """

    def __init__(self, on_done: Callable[[], None]) -> None:
        super().__init__()
        self._on_done = on_done

    def compose(self) -> ComposeResult:
        yield StepIndicator("preferences")
        with Vertical(id="preferences-panel"):
            yield Static("Your job preferences", id="preferences-title")
            yield Static(
                "Optional — help Cairn find the right opportunities. Leave blank to skip any."
            )
            for preference_type, label in _EDITABLE_PREFERENCE_TYPES:
                with Horizontal(classes="field-row"):
                    yield Static(label, classes="field-label")
                    yield Input(id=f"pref_{preference_type}")
            with Horizontal():
                yield Button("Continue →", id="continue", variant="success")
                yield Button("Skip", id="skip")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "skip":
            self._on_done()
            return
        if event.button.id != "continue":
            return
        app = _app(self)
        updates = {
            preference_type: self.query_one(f"#pref_{preference_type}", Input).value.strip()
            for preference_type, _label in _EDITABLE_PREFERENCE_TYPES
        }
        try:
            profile = app.runtime.profiles.get_profile(app.candidate_id)
        except NotFoundError:
            self._on_done()
            return
        merged = _merge_preference_updates(profile["preferences"]["items"], updates)
        app.runtime.profiles.update_preferences(app.candidate_id, merged)
        self._on_done()


class SourcesScreen(Screen[None]):
    """Onboarding step 7 (final): source setup + the first discovery cycle.
    Runs fully in No-LLM mode — never waits on provider configuration.
    Remotive (`src/cairn/connectors/remotive.py`) needs no per-company setup,
    so it's the one-click default here; Greenhouse/Lever/Ashby company boards
    are configured later (Settings/Sources — not yet built as its own
    screen; `DiscoveryService.add_source` is already there for it)."""

    DEFAULT_CSS = """
    SourcesScreen { align: center middle; }
    #sources-panel {
        width: 70; height: auto; border: round $border; padding: 1 2; background: $surface;
    }
    #sources-title { text-style: bold; color: $accent; }
    #sources-status { color: $text-muted; margin-top: 1; }
    """

    def __init__(self, on_done: Callable[[], None]) -> None:
        super().__init__()
        self._on_done = on_done

    def compose(self) -> ComposeResult:
        yield StepIndicator("sources")
        with Vertical(id="sources-panel"):
            yield Static("Discovery sources", id="sources-title")
            yield Static(
                "Enable a source to start finding jobs right away. Remotive needs no "
                "setup; company-specific boards (Greenhouse, Lever, Ashby) can be added "
                "later in Settings."
            )
            yield Static("", id="sources-status")
            with Horizontal():
                yield Button(
                    "Enable Remotive & start discovery", id="enable_and_run", variant="success"
                )
                yield Button("Finish without a source", id="skip_sources")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "skip_sources":
            self._on_done()
            return
        if event.button.id == "enable_and_run":
            self.query_one("#enable_and_run", Button).disabled = True
            self.query_one("#sources-status", Static).update("Starting discovery…")
            self.run_worker(self._enable_and_run(), exclusive=True)

    async def _enable_and_run(self) -> None:
        from cairn.discovery.schemas import SourceCreate

        discovery = _app(self).runtime.discovery
        existing = next(
            (s for s in discovery.list_sources() if s["connector_type"] == "remotive"), None
        )
        if existing is None:
            source_id = discovery.add_source(
                SourceCreate(
                    name="remotive-default",
                    connector_type="remotive",
                    board_identifier="",
                    company_name="Remotive",
                )
            )
        else:
            source_id = existing["id"]
            if not existing["enabled"]:
                discovery.set_source_enabled(source_id, True)
        try:
            summary = await discovery.run(source_ids=[source_id], trigger="onboarding")
            self.query_one("#sources-status", Static).update(
                f"Found {summary.fetched} job(s) — {summary.created} new."
            )
        except Exception as exc:  # noqa: BLE001 — surfaced, never fatal to onboarding
            self.query_one("#sources-status", Static).update(f"Discovery failed: {exc}")
        self.set_timer(1.0, self._on_done)


# The full 7-step onboarding sequence from the design doc, imported from
# `onboarding_frame` so the dispatcher and the seven-dot indicator can never
# drift apart. Every step now has a screen (see `_make_step_screen`).
_STEP_ORDER = STEP_ORDER
_IMPLEMENTED_STEPS = set(STEP_ORDER)


def start_onboarding(app: CairnApp, on_finished: Callable[[], None]) -> None:
    """Entry point: pushes the first screen for `WorkspaceConfig.onboarding_step`
    (so an interrupted onboarding resumes where it left off) and chains
    forward from there. Pushes exactly one screen — callers that need to pop
    something first (e.g. a just-finished splash) must do so before calling
    this, since `start_onboarding` itself never pops."""
    config = load_workspace_config(app.runtime.settings)
    step = config.onboarding_step if config.onboarding_step in _STEP_ORDER else "welcome"
    app.push_screen(_make_step_screen(app, step, on_finished))


def _advance(app: CairnApp, current_step: str, on_finished: Callable[[], None]) -> None:
    """Moves from `current_step` to the next one. If the sequence is
    exhausted or the next step isn't built yet, onboarding is marked
    complete and `on_finished` (which pops the current step screen itself)
    lands the candidate on the dashboard — this function does not pop in
    that branch, to avoid a double pop."""
    index = _STEP_ORDER.index(current_step)
    next_step = _STEP_ORDER[index + 1] if index + 1 < len(_STEP_ORDER) else None
    if next_step is None or next_step not in _IMPLEMENTED_STEPS:
        config = load_workspace_config(app.runtime.settings)
        config.onboarding_complete = True
        save_workspace_config(app.runtime.settings, config)
        on_finished()
        return
    config = load_workspace_config(app.runtime.settings)
    config.onboarding_step = next_step
    save_workspace_config(app.runtime.settings, config)
    app.pop_screen()
    app.push_screen(_make_step_screen(app, next_step, on_finished))


def _goto(app: CairnApp, step: str, on_finished: Callable[[], None]) -> None:
    """Jumps directly to `step` (used by "Re-import a different file" to go
    back to the resume step) without treating it as forward progress — still
    persists `onboarding_step` so an interruption here resumes at the right
    place, same as `_advance`."""
    config = load_workspace_config(app.runtime.settings)
    config.onboarding_step = step
    save_workspace_config(app.runtime.settings, config)
    app.pop_screen()
    app.push_screen(_make_step_screen(app, step, on_finished))


def _make_step_screen(app: CairnApp, step: str, on_finished: Callable[[], None]) -> Screen[None]:
    if step == "welcome":
        return WelcomeScreen(on_done=lambda: _advance(app, "welcome", on_finished))
    if step == "theme":
        return SettingsScreen(on_continue=lambda: _advance(app, "theme", on_finished))
    if step == "provider":
        return ProviderScreen(on_done=lambda: _advance(app, "provider", on_finished))
    if step == "resume":
        return ResumeImportScreen(on_done=lambda: _advance(app, "resume", on_finished))
    if step == "profile_review":
        return ProfileReviewScreen(
            on_done=lambda: _advance(app, "profile_review", on_finished),
            on_reimport=lambda: _goto(app, "resume", on_finished),
        )
    if step == "preferences":
        return PreferencesScreen(on_done=lambda: _advance(app, "preferences", on_finished))
    if step == "sources":
        return SourcesScreen(on_done=lambda: _advance(app, "sources", on_finished))
    raise AssertionError(f"no onboarding screen for step {step!r}")
