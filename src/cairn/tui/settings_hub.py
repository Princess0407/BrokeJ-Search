"""The ten-section Settings hub (post-onboarding), matching the approved
design's `NAV_SECTIONS`. This is a different screen from
`settings_screen.SettingsScreen` — that one stays onboarding's lightweight
theme-only step; this is what `DashboardScreen`'s `t` binding opens.

Every section renders real, currently-available state from the existing
application services — never a decorative placeholder. Stage 3 (this file)
builds the shared nav/content-switcher architecture plus full content for
Overview, Workspace and Appearance; AI & Models' interactive provider forms
land in Stage 4, and Discovery/Notifications/Resume & Tailoring/Privacy &
Data/Background Services/Diagnostics get their full interactive controls in
Stage 6 — those six sections show real, honest current-state summaries in
the meantime, not a "coming soon" stub.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime
from importlib import metadata
from typing import TYPE_CHECKING, Any, cast

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Checkbox, ContentSwitcher, Input, OptionList, Select, Static
from textual.widgets.option_list import Option

from cairn.core.exceptions import BrokeJError, NotFoundError, TelegramError
from cairn.llm.credential_store import SystemKeyringStore
from cairn.notifications.telegram import CATEGORY_KINDS
from cairn.tui.theme import CAIRN_THEMES, display_name
from cairn.tui.workspace import ProviderEntry, load_workspace_config, save_workspace_config

# The only task types the router actually dispatches today (see
# `cairn.llm.schemas.TaskType`) -- the per-task assignment UI only ever
# offers these two, never a fabricated richer task list.
_TASK_TYPES = ["text_completion", "embedding"]
_TASK_LABELS = {"text_completion": "Text completion", "embedding": "Embedding"}

_CATEGORY_LABELS = {
    "strong_match": "Strong job matches",
    "manual_review": "Opportunities needing manual review",
    "new_opportunity": "Newly discovered jobs",
    "daily_digest": "Daily opportunity digest",
    "application_reminder": "Application reminders",
    "resume_review_reminder": "Resume/material review reminders",
    "background_failure": "Background services need attention",
}

if TYPE_CHECKING:
    from cairn.tui.app import CairnApp


def _app(screen: Screen[Any]) -> CairnApp:
    return cast("CairnApp", screen.app)


# (key, label, description) -- verbatim from the approved design's
# `NAV_SECTIONS` array (`Cairn Settings.dc.html`).
NAV_SECTIONS: list[tuple[str, str, str]] = [
    (
        "overview",
        "Overview",
        "An at-a-glance view of how Cairn is configured, and what still needs attention.",
    ),
    (
        "workspace",
        "Workspace",
        "Local workspace identity, general preferences and storage locations.",
    ),
    (
        "appearance",
        "Appearance",
        "Pick a theme, preview it against real Cairn components, then apply it everywhere.",
    ),
    (
        "ai",
        "AI & Models",
        "Choose an inference mode, manage providers, and control what each task is allowed "
        "to send.",
    ),
    ("discovery", "Discovery", "Job sources, scan frequency and connector health."),
    (
        "notifications",
        "Notifications",
        "Connect Telegram, choose what you hear about, and set quiet hours.",
    ),
    (
        "resume",
        "Resume & Tailoring",
        "Master resume, templates, output preferences and tailoring safeguards.",
    ),
    (
        "privacy",
        "Privacy & Data",
        "What stays local, what can leave this device, and how to export, back up or delete it.",
    ),
    (
        "background",
        "Background Services",
        "The local daemon that runs discovery, notifications and other scheduled work.",
    ),
    (
        "diagnostics",
        "Diagnostics",
        "Version info and health checks for troubleshooting, with secrets redacted.",
    ),
]


class SettingsHub(Screen[None]):
    """Sidebar nav + a `ContentSwitcher` panel per section. All theme tokens,
    no hardcoded colors -- repaints immediately on a theme change like every
    other screen."""

    CSS = """
    SettingsHub { layout: horizontal; }
    #settings-nav {
        width: 28; border-right: solid $border; background: $surface;
    }
    #settings-content { width: 1fr; padding: 1 2; }
    .settings-section-title { text-style: bold; color: $accent; margin-bottom: 1; }
    .settings-section-desc { color: $text-muted; margin-bottom: 1; }
    .settings-row {
        height: auto; border: round $border; padding: 1; margin-bottom: 1; background: $surface;
    }
    .settings-label { color: $text-muted; width: 24; }
    .settings-value { color: $foreground; }
    .mono { color: $text-muted; }
    """

    def __init__(self) -> None:
        super().__init__()
        self._preview_theme_name: str | None = None
        self._add_provider_kind: str | None = None
        self._editing_provider: str | None = None
        self._telegram_linking: Any = None
        self._telegram_bot_info: dict[str, Any] | None = None
        self._telegram_code: str | None = None
        self._telegram_deep_link: str | None = None
        self._telegram_error: str | None = None

    def compose(self) -> ComposeResult:
        with Horizontal():
            with Vertical(id="settings-nav"):
                option_list = OptionList(
                    *[Option(label, id=key) for key, label, _ in NAV_SECTIONS],
                    id="settings-nav-list",
                )
                yield option_list
            with ContentSwitcher(initial="panel-overview", id="settings-content"):
                for key, _label, _desc in NAV_SECTIONS:
                    with VerticalScroll(id=f"panel-{key}"):
                        yield Static(id=f"{key}-body")

    def on_mount(self) -> None:
        self.query_one("#settings-nav-list", OptionList).focus()
        self._render_section("overview")

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        key = str(event.option.id)
        self.query_one("#settings-content", ContentSwitcher).current = f"panel-{key}"
        self._render_section(key)

    def _goto(self, key: str) -> None:
        self.query_one("#settings-nav-list", OptionList).highlighted = next(
            i for i, (k, _, _) in enumerate(NAV_SECTIONS) if k == key
        )
        self.query_one("#settings-content", ContentSwitcher).current = f"panel-{key}"
        self._render_section(key)

    def _render_section(self, key: str) -> None:
        # `remove_children()` returns an `AwaitRemove` -- a same-panel
        # re-render that mounted before it actually finished could collide
        # on a repeated widget id (e.g. the notification category
        # checkboxes, or the add-provider form's `#f-*` inputs across
        # several edits). Doing the remove+mount in a worker lets the
        # removal complete first without making every one of this method's
        # ~20 call sites async.
        self.run_worker(self._render_section_async(key), exclusive=True, group=f"render-{key}")

    async def _render_section_async(self, key: str) -> None:
        builder = getattr(self, f"_build_{key}", None)
        if builder is None:
            return
        panel = self.query_one(f"#panel-{key}", VerticalScroll)
        await panel.remove_children()
        for widget in builder():
            panel.mount(widget)

    # -- Overview -----------------------------------------------------

    def _build_overview(self) -> list[Any]:
        app = _app(self)
        widgets: list[Any] = [
            Static("Settings", classes="settings-section-title"),
            Static(
                "An at-a-glance view of how Cairn is configured, and what still needs attention.",
                classes="settings-section-desc",
            ),
        ]
        rows = [
            ("workspace", "Workspace", self._workspace_summary()),
            ("appearance", "Appearance", f"Theme: {display_name(app.theme)}"),
            ("ai", "AI & Models", self._ai_summary()),
            ("discovery", "Discovery", self._discovery_summary()),
            ("notifications", "Notifications", "Telegram: not connected"),
            ("resume", "Resume & Tailoring", self._resume_summary()),
            ("privacy", "Privacy & Data", self._privacy_summary()),
            ("background", "Background Services", self._background_summary()),
            ("diagnostics", "Diagnostics", "Version info and health checks"),
        ]
        for key, label, detail in rows:
            widgets.append(_OverviewRow(key, label, detail))
        return widgets

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id and event.button.id.startswith("goto-"):
            self._goto(event.button.id.removeprefix("goto-"))
        elif event.button.id == "apply-theme":
            self._apply_previewed_theme()
        elif event.button.id and event.button.id.startswith("preview-"):
            self._preview_theme_name = event.button.id.removeprefix("preview-")
            self._render_section("appearance")
        elif event.button.id == "ws-save":
            self._save_workspace_fields()
        elif event.button.id in ("add-local", "add-hosted", "add-custom"):
            self._add_provider_kind = event.button.id.removeprefix("add-")
            self._editing_provider = None
            self._render_section("ai")
        elif event.button.id == "cancel-add-provider":
            self._add_provider_kind = None
            self._editing_provider = None
            self._render_section("ai")
        elif event.button.id == "save-add-provider":
            self._save_add_provider()
        elif event.button.id and event.button.id.startswith("save-priority-"):
            self._save_priority(event.button.id.removeprefix("save-priority-"))
        elif event.button.id and event.button.id.startswith("test-"):
            self._test_provider_connection(event.button.id.removeprefix("test-"))
        elif event.button.id and event.button.id.startswith("edit-"):
            self._start_edit_provider(event.button.id.removeprefix("edit-"))
        elif event.button.id and event.button.id.startswith("remove-"):
            self._remove_provider(event.button.id.removeprefix("remove-"))
        elif event.button.id == "tg-validate":
            self._telegram_validate()
        elif event.button.id == "tg-generate-code":
            self._telegram_generate_code()
        elif event.button.id == "tg-check-link":
            self._telegram_check_link()
        elif event.button.id == "tg-send-test":
            self._telegram_send_test()
        elif event.button.id == "tg-disconnect":
            self._telegram_disconnect()
        elif event.button.id and event.button.id.startswith("source-scan-"):
            self._scan_source_now(event.button.id.removeprefix("source-scan-"))
        elif event.button.id == "revoke-all-consent":
            self._revoke_all_consent()
        elif event.button.id == "run-recovery":
            self._run_crash_recovery()
        elif event.button.id == "deliver-pending":
            self._deliver_pending_notifications()
        elif event.button.id == "check-provider-health":
            self._check_provider_health()

    def _workspace_summary(self) -> str:
        config = load_workspace_config(_app(self).runtime.settings)
        return f"{config.workspace_name} · {config.default_location or 'no default location'}"

    def _ai_summary(self) -> str:
        app = _app(self)
        mode = "No-LLM (default)" if not app.runtime.llm.providers else "Configured"
        count = len(app.runtime.llm.providers)
        return f"{mode} · {count} provider(s) configured"

    def _discovery_summary(self) -> str:
        sources = _app(self).runtime.discovery.list_sources()
        enabled = sum(1 for s in sources if s["enabled"])
        return f"{enabled}/{len(sources)} source(s) enabled"

    def _resume_summary(self) -> str:
        app = _app(self)
        try:
            app.runtime.profiles.get_profile(app.candidate_id)
        except NotFoundError:
            return "No resume imported yet"
        return "Resume imported"

    def _privacy_summary(self) -> str:
        jobs = len(_app(self).runtime.discovery.list_jobs(limit=100000))
        return f"{jobs} cached job(s) · all data local by default"

    def _background_summary(self) -> str:
        pending = len(_app(self).runtime.notifications.list_pending())
        return f"{pending} notification(s) pending"

    # -- Workspace ------------------------------------------------------

    def _build_workspace(self) -> list[Any]:
        app = _app(self)
        settings = app.runtime.settings
        config = load_workspace_config(settings)
        widgets: list[Any] = [
            Static("Workspace", classes="settings-section-title"),
            Static(
                "Local workspace identity, general preferences and storage locations.",
                classes="settings-section-desc",
            ),
            _FieldRow("Workspace name", Input(value=config.workspace_name, id="ws-name")),
            _FieldRow("Default location", Input(value=config.default_location, id="ws-location")),
            Button("Save", id="ws-save", variant="success"),
            Static("Workspace paths", classes="settings-section-title"),
            _FieldRow("Database", Static(settings.database_url)),
            _FieldRow("Source documents", Static(str(settings.source_storage))),
            _FieldRow("Local config", Static(str(settings.workspace_config_path))),
            Static("System clock", classes="settings-section-title"),
            _FieldRow(
                "Current time (local)",
                Static(datetime.now().astimezone().isoformat(timespec="seconds")),
            ),
        ]
        return widgets

    def _save_workspace_fields(self) -> None:
        app = _app(self)
        config = load_workspace_config(app.runtime.settings)
        name = self.query_one("#ws-name", Input).value.strip()
        config.workspace_name = name or "Default Workspace"
        config.default_location = self.query_one("#ws-location", Input).value.strip()
        save_workspace_config(app.runtime.settings, config)
        self.notify("Workspace preferences saved.")

    # -- Appearance -------------------------------------------------------

    def _build_appearance(self) -> list[Any]:
        app = _app(self)
        preview_name = self._preview_theme_name or app.theme
        preview_theme = next((t for t in CAIRN_THEMES if t.name == preview_name), None)
        widgets: list[Any] = [
            Static("Appearance", classes="settings-section-title"),
            Static(
                "Pick a theme, preview it against real Cairn components, then apply it everywhere.",
                classes="settings-section-desc",
            ),
        ]
        widgets.append(
            Horizontal(
                _ThemePickList(app.theme, self._preview_theme_name),
                _ThemePreview(preview_theme) if preview_theme else Static("No preview"),
            )
        )
        is_current = preview_name == app.theme
        widgets.append(
            Horizontal(
                Static(
                    f"Applied: {display_name(app.theme)}"
                    if is_current
                    else f"Previewing {display_name(preview_name)} — not yet applied"
                ),
                Button("Apply theme", id="apply-theme", disabled=is_current, variant="success"),
            )
        )
        return widgets

    def _apply_previewed_theme(self) -> None:
        app = _app(self)
        new_name = self._preview_theme_name
        if new_name is None or new_name == app.theme:
            return
        from cairn.tui.settings_screen import ThemeTransitionScreen

        old_name = app.theme

        def apply_theme() -> None:
            app.theme = new_name
            config = load_workspace_config(app.runtime.settings)
            config.theme = new_name
            save_workspace_config(app.runtime.settings, config)
            self._preview_theme_name = None
            self._render_section("appearance")

        app.push_screen(ThemeTransitionScreen(old_name, new_name, on_done=apply_theme))

    # -- AI & Models ------------------------------------------------------

    def _build_ai(self) -> list[Any]:
        app = _app(self)
        llm = app.runtime.llm
        widgets: list[Any] = [
            Static("AI & Models", classes="settings-section-title"),
            Static(
                "Choose an inference mode, manage providers, and control what each task is "
                "allowed to send.",
                classes="settings-section-desc",
            ),
            Static(self._ai_summary()),
        ]

        active_consents = {c["provider"] for c in llm.list_consents() if c["active"]}
        for name, provider in llm.providers.items():
            consented = provider.provider_type != "remote" or name in active_consents
            consent_note = (
                ""
                if provider.provider_type == "local"
                else (" · consented" if consented else " · consent NOT granted")
            )
            widgets.append(
                Vertical(
                    _FieldRow(
                        name,
                        Static(
                            f"{provider.provider_type} · model "
                            f"{getattr(provider, 'model', 'unknown')}{consent_note}"
                        ),
                    ),
                    Horizontal(
                        Static("Priority", classes="field-label"),
                        Input(
                            value=str(llm.get_priorities().get(name, 100)),
                            id=f"priority-{name}",
                        ),
                        Button("Save", id=f"save-priority-{name}"),
                        Button("Test connection", id=f"test-{name}"),
                        Button("Edit", id=f"edit-{name}"),
                        Button("Remove", id=f"remove-{name}", variant="error"),
                    ),
                    Static("", id=f"result-{name}", classes="mono"),
                    classes="settings-row",
                )
            )
        if not llm.providers:
            widgets.append(Static("No providers configured — running in No-LLM mode."))

        widgets.append(
            Static(
                "Edit a provider" if self._editing_provider else "Add a provider",
                classes="settings-section-title",
            )
        )
        if self._add_provider_kind is None:
            widgets.append(
                Horizontal(
                    Button("Add local provider", id="add-local"),
                    Button("Add hosted provider", id="add-hosted"),
                    Button("Add custom endpoint", id="add-custom"),
                )
            )
        else:
            config = load_workspace_config(app.runtime.settings)
            existing = next(
                (p for p in config.llm_providers if p.name == self._editing_provider), None
            )
            widgets.append(self._build_add_provider_form(self._add_provider_kind, existing))

        if llm.providers:
            widgets.append(Static("Task assignment", classes="settings-section-title"))
            widgets.append(
                Static(
                    'Which provider handles each kind of task. Leave on "Priority order" to '
                    "let priority decide. Privacy and consent checks apply either way -- an "
                    "assignment can never force a task to a provider that isn't allowed to "
                    "receive it.",
                    classes="settings-section-desc",
                )
            )
            assignments = llm.get_task_assignments()
            for task_type in _TASK_TYPES:
                options = [("Priority order", "__auto__")] + [
                    (name, name) for name in llm.providers
                ]
                widgets.append(
                    _FieldRow(
                        _TASK_LABELS[task_type],
                        Select(
                            options,
                            value=assignments.get(task_type, "__auto__"),
                            id=f"task-assign-{task_type}",
                        ),
                    )
                )
        return widgets

    def _build_add_provider_form(self, kind: str, existing: ProviderEntry | None) -> Any:
        url = existing.base_url if existing else ""
        model = existing.model if existing else ""
        name_val = existing.name if existing else ""
        # Renaming would orphan the stored credential and any task
        # assignment pointing at the old name -- edit in place instead.
        name_input = Input(
            value=name_val, placeholder="openai", id="f-name", disabled=bool(existing)
        )
        name_field = _FieldRow("Display name", name_input)
        fields: list[Any] = []
        if kind == "local":
            fields = [
                _FieldRow(
                    "Base URL",
                    Input(value=url, placeholder="http://127.0.0.1:11434/v1", id="f-url"),
                ),
                _FieldRow("Model", Input(value=model, placeholder="llama3", id="f-model")),
            ]
        elif kind == "hosted":
            fields = [
                name_field,
                _FieldRow(
                    "Base URL",
                    Input(value=url, placeholder="https://api.openai.com/v1", id="f-url"),
                ),
                _FieldRow("Model", Input(value=model, placeholder="gpt-4o-mini", id="f-model")),
                _FieldRow(
                    "API key" + (" (leave blank to keep current)" if existing else ""),
                    Input(password=True, id="f-key"),
                ),
            ]
        else:  # custom
            fields = [
                name_field,
                _FieldRow("Base URL", Input(value=url, id="f-url")),
                _FieldRow("Model", Input(value=model, id="f-model")),
                _FieldRow(
                    "API key (optional"
                    + (", leave blank to keep current" if existing else "")
                    + ")",
                    Input(password=True, id="f-key"),
                ),
            ]
        title = f"Editing {existing.name!r}" if existing else f"New {kind} provider"
        return Vertical(
            Static(title, classes="settings-section-desc"),
            *fields,
            Horizontal(
                Button("Save provider", id="save-add-provider", variant="success"),
                Button("Cancel", id="cancel-add-provider"),
            ),
            Static("", id="add-provider-result", classes="mono"),
            classes="settings-row",
        )

    def _save_add_provider(self) -> None:
        app = _app(self)
        kind = self._add_provider_kind
        assert kind is not None
        editing = self._editing_provider
        llm = app.runtime.llm
        base_url = self.query_one("#f-url", Input).value.strip()
        model = self.query_one("#f-model", Input).value.strip()
        try:
            if kind == "local":
                llm.configure_local_provider(base_url=base_url, model=model)
                name = "local"
            else:
                name = self.query_one("#f-name", Input).value.strip()
                api_key = self.query_one("#f-key", Input).value.strip()
                if not name:
                    raise BrokeJError("A display name is required.")
                if kind == "hosted":
                    if not api_key:
                        if editing:
                            api_key = llm.get_stored_hosted_api_key(name) or ""
                        if not api_key:
                            raise BrokeJError("Hosted providers require an API key.")
                    llm.configure_hosted_provider(
                        name=name, base_url=base_url, model=model, api_key=api_key
                    )
                else:
                    if not api_key and editing:
                        api_key = llm.get_stored_hosted_api_key(name) or ""
                    llm.configure_custom_provider(
                        name=name, base_url=base_url, model=model, api_key=api_key or None
                    )
        except BrokeJError as exc:
            self.query_one("#add-provider-result", Static).update(f"Failed: {exc}")
            return

        config = load_workspace_config(app.runtime.settings)
        existing_priority = next((p.priority for p in config.llm_providers if p.name == name), 100)
        config.llm_providers = [p for p in config.llm_providers if p.name != name]
        config.llm_providers.append(
            ProviderEntry(
                kind=kind, name=name, base_url=base_url, model=model, priority=existing_priority
            )
        )
        save_workspace_config(app.runtime.settings, config)
        llm.set_priority(name, existing_priority)
        self._add_provider_kind = None
        self._editing_provider = None
        self._render_section("ai")
        self.notify(f"Provider {name!r} saved.")

    def _start_edit_provider(self, name: str) -> None:
        app = _app(self)
        provider = app.runtime.llm.providers.get(name)
        if provider is None:
            return
        config = load_workspace_config(app.runtime.settings)
        existing = next((p for p in config.llm_providers if p.name == name), None)
        kind = (
            existing.kind
            if existing
            else ("local" if provider.provider_type == "local" else "hosted")
        )
        self._add_provider_kind = kind
        self._editing_provider = name
        self._render_section("ai")

    def _save_priority(self, name: str) -> None:
        app = _app(self)
        llm = app.runtime.llm
        raw = self.query_one(f"#priority-{name}", Input).value.strip()
        try:
            priority = int(raw)
        except ValueError:
            self.query_one(f"#result-{name}", Static).update("Priority must be a whole number.")
            return
        llm.set_priority(name, priority)
        config = load_workspace_config(app.runtime.settings)
        for entry in config.llm_providers:
            if entry.name == name:
                entry.priority = priority
        save_workspace_config(app.runtime.settings, config)
        self.query_one(f"#result-{name}", Static).update(f"Priority saved: {priority}")

    def _test_provider_connection(self, name: str) -> None:
        app = _app(self)
        health = app.runtime.llm.test_connectivity(name)
        status = "reachable" if health.available else f"unreachable ({health.error})"
        self.query_one(f"#result-{name}", Static).update(f"{name}: {status}")

    def _remove_provider(self, name: str) -> None:
        app = _app(self)
        app.runtime.llm.remove_provider(name)
        config = load_workspace_config(app.runtime.settings)
        config.llm_providers = [p for p in config.llm_providers if p.name != name]
        config.task_assignments = {k: v for k, v in config.task_assignments.items() if v != name}
        save_workspace_config(app.runtime.settings, config)
        self._render_section("ai")
        self.notify(f"Provider {name!r} removed.")

    def on_select_changed(self, event: Select.Changed) -> None:
        select_id = event.select.id or ""
        if select_id.startswith("task-assign-"):
            task_type = select_id.removeprefix("task-assign-")
            app = _app(self)
            value = None if event.value == "__auto__" else str(event.value)
            app.runtime.llm.set_task_assignment(task_type, value)
            config = load_workspace_config(app.runtime.settings)
            if value is None:
                config.task_assignments.pop(task_type, None)
            else:
                config.task_assignments[task_type] = value
            save_workspace_config(app.runtime.settings, config)

    # -- Discovery --------------------------------------------------------

    def _build_discovery(self) -> list[Any]:
        app = _app(self)
        sources = app.runtime.discovery.list_sources()
        widgets: list[Any] = [
            Static("Discovery", classes="settings-section-title"),
            Static(
                "Job sources, scan frequency and connector health.",
                classes="settings-section-desc",
            ),
        ]
        for source in sources:
            last = source["last_successful_at"] or "never"
            widgets.append(
                Vertical(
                    _FieldRow(
                        source["name"],
                        Static(f"{source['connector_type']} · last success: {last}"),
                    ),
                    Horizontal(
                        Checkbox(
                            "Enabled",
                            value=source["enabled"],
                            id=f"source-enabled-{source['id']}",
                        ),
                        Button("Scan now", id=f"source-scan-{source['id']}"),
                    ),
                    Static("", id=f"source-result-{source['id']}", classes="mono"),
                    classes="settings-row",
                )
            )
        if not sources:
            widgets.append(Static("No sources configured yet — add one during onboarding."))
        return widgets

    def _scan_source_now(self, source_id: str) -> None:
        self.query_one(f"#source-result-{source_id}", Static).update("Scanning…")
        self.run_worker(self._scan_source_async(source_id), exclusive=True, group="discovery-scan")

    async def _scan_source_async(self, source_id: str) -> None:
        app = _app(self)
        try:
            summary = await app.runtime.discovery.run(source_ids=[source_id], trigger="manual")
        except Exception as exc:  # noqa: BLE001 -- surfaced to the user, not re-raised
            result = f"Failed: {exc}"
        else:
            total = summary.sources_succeeded + summary.sources_failed
            result = f"Done — {summary.sources_succeeded}/{total} succeeded, {summary.created} new"
        try:
            self.query_one(f"#source-result-{source_id}", Static).update(result)
        except Exception:  # noqa: BLE001 -- the panel may have been re-rendered away
            pass

    # -- Notifications ------------------------------------------------------

    def _build_notifications(self) -> list[Any]:
        app = _app(self)
        config = load_workspace_config(app.runtime.settings)
        widgets: list[Any] = [
            Static("Notifications", classes="settings-section-title"),
            Static(
                "Connect Telegram and choose what you hear about.",
                classes="settings-section-desc",
            ),
        ]

        if config.telegram_chat_id:
            widgets.append(self._build_telegram_connected(config))
            widgets.append(Static("What you hear about", classes="settings-section-title"))
            for category in CATEGORY_KINDS:
                widgets.append(
                    Checkbox(
                        _CATEGORY_LABELS.get(category, category),
                        value=config.notification_categories.get(category, True),
                        id=f"notif-cat-{category}",
                    )
                )
            widgets.append(
                Static(
                    'Only "Background services need attention" has a real producer today '
                    "(discovery run failures) -- the others are honestly-persisted preferences "
                    "waiting on the evaluation/application features that would raise them.",
                    classes="settings-section-desc",
                )
            )
        elif self._telegram_bot_info:
            widgets.append(self._build_telegram_linking())
        else:
            status = "Not connected"
            if self._telegram_error:
                status += f" — {self._telegram_error}"
            widgets.append(
                Vertical(
                    Static(status),
                    _FieldRow("Bot token", Input(password=True, id="tg-token")),
                    Button("Connect", id="tg-validate", variant="success"),
                    classes="settings-row",
                )
            )
        return widgets

    def _build_telegram_linking(self) -> Any:
        info = self._telegram_bot_info
        assert info is not None
        rows: list[Any] = [
            Static(f"Bot @{info.get('username')} verified. Not yet linked to a chat."),
        ]
        if self._telegram_code:
            rows.append(Static(f"Open this link and press Start: {self._telegram_deep_link}"))
            rows.append(Static(f"Code: {self._telegram_code} (expires in 10 minutes)"))
            rows.append(Button("I've pressed Start — check", id="tg-check-link"))
        else:
            rows.append(Button("Generate linking code", id="tg-generate-code"))
        rows.append(Static(self._telegram_error or "", id="tg-link-result", classes="mono"))
        return Vertical(*rows, classes="settings-row")

    def _build_telegram_connected(self, config: Any) -> Any:
        return Vertical(
            Static(f"Connected: @{config.telegram_bot_username} · chat linked"),
            Horizontal(
                Button("Send test message", id="tg-send-test"),
                Button("Disconnect", id="tg-disconnect", variant="error"),
            ),
            Static(self._telegram_error or "", id="tg-connected-result", classes="mono"),
            classes="settings-row",
        )

    def _telegram_validate(self) -> None:
        from cairn.notifications.telegram import TelegramClient, TelegramLinkingService

        app = _app(self)
        token = self.query_one("#tg-token", Input).value.strip()
        try:
            linking = TelegramLinkingService(TelegramClient(token))
            info = linking.validate_bot()
        except TelegramError as exc:
            self._telegram_error = str(exc)
            self._render_section("notifications")
            return
        SystemKeyringStore().set("telegram:bot_token", token)
        config = load_workspace_config(app.runtime.settings)
        config.telegram_bot_username = info.get("username")
        save_workspace_config(app.runtime.settings, config)
        self._telegram_linking = linking
        self._telegram_bot_info = info
        self._telegram_error = None
        self._render_section("notifications")

    def _telegram_generate_code(self) -> None:
        assert self._telegram_linking is not None
        code, deep_link = self._telegram_linking.generate_linking_code()
        self._telegram_code = code
        self._telegram_deep_link = deep_link
        self._render_section("notifications")

    def _telegram_check_link(self) -> None:
        app = _app(self)
        assert self._telegram_linking is not None and self._telegram_code is not None
        chat_id = self._telegram_linking.check_linking(self._telegram_code)
        if chat_id is None:
            self._telegram_error = "Not linked yet -- open the link, press Start, then check again."
            self._render_section("notifications")
            return
        config = load_workspace_config(app.runtime.settings)
        config.telegram_chat_id = chat_id
        save_workspace_config(app.runtime.settings, config)
        from cairn.tui.telegram_sync import apply_persisted_telegram

        apply_persisted_telegram(app.runtime.notifications, config, SystemKeyringStore())
        self._telegram_code = None
        self._telegram_error = None
        self._render_section("notifications")
        self.notify("Telegram connected.")

    def _telegram_send_test(self) -> None:
        app = _app(self)
        config = load_workspace_config(app.runtime.settings)
        token = SystemKeyringStore().get("telegram:bot_token")
        if not token or not config.telegram_chat_id:
            return
        from cairn.notifications.telegram import TelegramClient, TelegramLinkingService

        try:
            TelegramLinkingService(TelegramClient(token)).send_test_message(config.telegram_chat_id)
        except TelegramError as exc:
            self._telegram_error = str(exc)
        else:
            self._telegram_error = None
            self.notify("Test message sent.")
        self._render_section("notifications")

    def _telegram_disconnect(self) -> None:
        app = _app(self)
        SystemKeyringStore().delete("telegram:bot_token")
        config = load_workspace_config(app.runtime.settings)
        config.telegram_chat_id = None
        config.telegram_bot_username = None
        save_workspace_config(app.runtime.settings, config)
        from cairn.notifications.adapters import ConsoleNotificationAdapter

        app.runtime.notifications.adapter = ConsoleNotificationAdapter()
        self._telegram_linking = None
        self._telegram_bot_info = None
        self._telegram_code = None
        self._telegram_error = None
        self._render_section("notifications")
        self.notify("Telegram disconnected.")

    def _toggle_notification_category(self, category: str, enabled: bool) -> None:
        app = _app(self)
        config = load_workspace_config(app.runtime.settings)
        config.notification_categories[category] = enabled
        save_workspace_config(app.runtime.settings, config)

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        checkbox_id = event.checkbox.id or ""
        if checkbox_id.startswith("notif-cat-"):
            self._toggle_notification_category(checkbox_id.removeprefix("notif-cat-"), event.value)
        elif checkbox_id.startswith("source-enabled-"):
            source_id = checkbox_id.removeprefix("source-enabled-")
            _app(self).runtime.discovery.set_source_enabled(source_id, event.value)

    # -- Resume & Tailoring -----------------------------------------------

    def _build_resume(self) -> list[Any]:
        app = _app(self)
        widgets: list[Any] = [
            Static("Resume & Tailoring", classes="settings-section-title"),
            Static(
                "Master resume, templates, output preferences and tailoring safeguards.",
                classes="settings-section-desc",
            ),
        ]
        try:
            profile = app.runtime.profiles.get_profile(app.candidate_id)
        except NotFoundError:
            widgets.append(Static("No resume imported yet."))
            return widgets
        widgets.append(_FieldRow("Entities parsed", Static(str(len(profile["entities"])))))
        widgets.append(_FieldRow("Skills identified", Static(str(len(profile["skills"])))))
        widgets.append(
            Static(
                "Candidate approval before export cannot be disabled — every tailored resume "
                "stays evidence-checked.",
                classes="settings-section-desc",
            )
        )
        tailored = app.runtime.tailoring.list_for_candidate(app.candidate_id)
        widgets.append(Static("Tailored resume history", classes="settings-section-title"))
        if not tailored:
            widgets.append(Static("No tailored resume has been generated yet."))
        for result in tailored:
            widgets.append(
                _FieldRow(
                    result.job_id,
                    Static(
                        f"{result.approval_status} · {result.compilation.status} · "
                        f"generated {result.generated_at.date().isoformat()}"
                    ),
                )
            )
        return widgets

    # -- Privacy & Data -----------------------------------------------------

    def _build_privacy(self) -> list[Any]:
        app = _app(self)
        settings = app.runtime.settings
        jobs = len(app.runtime.discovery.list_jobs(limit=100000))
        applications = len(app.runtime.applications.list_for_candidate(app.candidate_id))
        widgets: list[Any] = [
            Static("Privacy & Data", classes="settings-section-title"),
            Static(
                "What stays local, what can leave this device, and how to export, back up or "
                "delete it.",
                classes="settings-section-desc",
            ),
            Static(
                f"All data lives at {settings.source_storage} by default. Nothing leaves this "
                "device unless a hosted provider is configured and explicitly permitted."
            ),
            _FieldRow("Cached jobs", Static(str(jobs))),
            _FieldRow("Applications", Static(str(applications))),
        ]
        consents = app.runtime.llm.list_consents()
        active = [c for c in consents if c["active"]]
        widgets.append(Static("Remote provider consent", classes="settings-section-title"))
        if not active:
            widgets.append(Static("No remote provider currently has active consent."))
        else:
            for consent in active:
                widgets.append(
                    _FieldRow(
                        str(consent["provider"]),
                        Static(f"consented {consent['consented_at']}"),
                    )
                )
            widgets.append(
                Button("Revoke all remote consent", id="revoke-all-consent", variant="error")
            )
        return widgets

    def _revoke_all_consent(self) -> None:
        app = _app(self)
        for consent in app.runtime.llm.list_consents():
            if consent["active"]:
                app.runtime.llm.revoke_consent(str(consent["provider"]))
        self._render_section("privacy")
        self.notify("All remote provider consent revoked.")

    # -- Background Services -------------------------------------------------

    def _build_background(self) -> list[Any]:
        app = _app(self)
        health = app.runtime.discovery.health_report()
        pending = len(app.runtime.notifications.list_pending())
        widgets: list[Any] = [
            Static("Background Services", classes="settings-section-title"),
            Static(
                "The local daemon that runs discovery, notifications and other scheduled work.",
                classes="settings-section-desc",
            ),
            Static(
                "The daemon runs as a separate process (`cairn daemon health`/`recover`) — "
                "not managed from inside this TUI process."
            ),
            _FieldRow("Pending retries", Static(str(health.get("pending_retries", 0)))),
            _FieldRow("Notification outbox pending", Static(str(pending))),
            _FieldRow("Stuck runs (>15 min)", Static(str(health.get("stuck_runs", 0)))),
            Horizontal(
                Button("Run crash recovery now", id="run-recovery"),
                Button("Deliver pending notifications now", id="deliver-pending"),
            ),
            Static("", id="background-result", classes="mono"),
        ]
        return widgets

    def _run_crash_recovery(self) -> None:
        app = _app(self)
        result = app.runtime.discovery.recover_interrupted_runs()
        self.query_one("#background-result", Static).update(
            f"Recovered {result.get('source_runs', 0)} interrupted source run(s)."
        )

    def _deliver_pending_notifications(self) -> None:
        self.query_one("#background-result", Static).update("Delivering…")
        self.run_worker(self._deliver_pending_async(), exclusive=True, group="deliver-pending")

    async def _deliver_pending_async(self) -> None:
        app = _app(self)
        result = await asyncio.to_thread(app.runtime.notifications.deliver_pending)
        try:
            self.query_one("#background-result", Static).update(
                f"Delivered {result['delivered']}, deferred {result['deferred']}, "
                f"failed {result['failed']}."
            )
        except Exception:  # noqa: BLE001 -- panel may have been re-rendered away
            pass

    # -- Diagnostics ----------------------------------------------------------

    def _build_diagnostics(self) -> list[Any]:
        app = _app(self)
        try:
            cairn_version = metadata.version("cairn")
        except metadata.PackageNotFoundError:
            cairn_version = "unknown (not installed as a package)"
        mode = "No-LLM (default)" if not app.runtime.llm.providers else "Configured"
        widgets: list[Any] = [
            Static("Diagnostics", classes="settings-section-title"),
            Static(
                "Version info and health checks for troubleshooting, with secrets redacted.",
                classes="settings-section-desc",
            ),
            _FieldRow("Cairn version", Static(cairn_version, classes="mono")),
            _FieldRow("Python", Static(sys.version.split()[0], classes="mono")),
            _FieldRow(
                "Workspace", Static(str(app.runtime.settings.source_storage), classes="mono")
            ),
            _FieldRow("Operating mode", Static(mode)),
            Static(
                "API keys, tokens, resume content and candidate information are never shown here.",
                classes="settings-section-desc",
            ),
        ]
        discovery_health = app.runtime.discovery.health_report()
        config = load_workspace_config(app.runtime.settings)
        widgets.append(Static("Connector & daemon health", classes="settings-section-title"))
        widgets.append(
            _FieldRow(
                "Discovery",
                Static(f"{discovery_health.get('pending_retries', 0)} pending retr(y/ies)"),
            )
        )
        widgets.append(
            _FieldRow(
                "Telegram",
                Static("connected" if config.telegram_chat_id else "not connected"),
            )
        )
        widgets.append(Button("Check provider health now", id="check-provider-health"))
        for name in app.runtime.llm.providers:
            widgets.append(Static("", id=f"diag-health-{name}", classes="mono"))
        return widgets

    def _check_provider_health(self) -> None:
        self.run_worker(self._check_provider_health_async(), exclusive=True, group="diag-health")

    async def _check_provider_health_async(self) -> None:
        app = _app(self)
        reports = await asyncio.to_thread(app.runtime.llm.doctor)
        for report in reports:
            status = "reachable" if report.available else f"unreachable ({report.error})"
            try:
                self.query_one(f"#diag-health-{report.provider}", Static).update(
                    f"{report.provider}: {status} ({report.circuit_state})"
                )
            except Exception:  # noqa: BLE001 -- panel may have been re-rendered away
                pass


class _OverviewRow(Horizontal):
    """One clickable Overview row: a section's label + a real, current-state
    detail line, plus an "Open" button that jumps the hub to that section."""

    DEFAULT_CSS = """
    _OverviewRow {
        height: auto; border: round $border; padding: 1; margin-bottom: 1; background: $surface;
    }
    _OverviewRow .overview-label { color: $foreground; width: 1fr; }
    _OverviewRow .overview-detail { color: $text-muted; width: 1fr; }
    """

    def __init__(self, key: str, label: str, detail: str) -> None:
        super().__init__()
        self._key = key
        self._label = label
        self._detail = detail

    def compose(self) -> ComposeResult:
        yield Static(self._label, classes="overview-label")
        yield Static(self._detail, classes="overview-detail")
        yield Button("Open", id=f"goto-{self._key}")


class _FieldRow(Horizontal):
    """A label + one value/input widget, the same row shape used throughout
    the hub's sections."""

    DEFAULT_CSS = """
    _FieldRow { height: auto; margin-bottom: 1; }
    _FieldRow .field-label { color: $text-muted; width: 24; }
    """

    def __init__(self, label: str, value_widget: Any) -> None:
        super().__init__()
        self._label = label
        self._value_widget = value_widget

    def compose(self) -> ComposeResult:
        yield Static(self._label, classes="field-label")
        yield self._value_widget


class _ThemePickList(Vertical):
    """All registered themes, one `Button` per row (click to preview — never
    applies until "Apply theme" is pressed)."""

    DEFAULT_CSS = """
    _ThemePickList { width: 28; border: round $border; height: auto; max-height: 24; }
    _ThemePickList Button { width: 100%; }
    """

    def __init__(self, current_theme: str, previewing: str | None) -> None:
        super().__init__()
        self._current_theme = current_theme
        self._previewing = previewing

    def compose(self) -> ComposeResult:
        for theme in CAIRN_THEMES:
            marker = "✓ " if theme.name == self._current_theme else "  "
            yield Button(f"{marker}{display_name(theme.name)}", id=f"preview-{theme.name}")


class _ThemePreview(Vertical):
    """A small mock of Cairn's own chrome rendered in the *previewed* theme's
    literal colors (not the app's current `$variables`) -- this has to show a
    theme other than whatever is currently active, so it can't use Textual's
    reactive CSS tokens."""

    DEFAULT_CSS = """
    _ThemePreview { width: 1fr; height: auto; border: round $border; padding: 1; }
    """

    def __init__(self, theme: Any) -> None:
        super().__init__()
        self._theme = theme

    def compose(self) -> ComposeResult:
        yield Static("CAIRN · your next foothold", id="preview-header")
        yield Static("ML Infrastructure Intern — 92% match", id="preview-job")
        yield Static("Evaluation complete", id="preview-status")

    def on_mount(self) -> None:
        theme = self._theme
        self.styles.background = theme.background
        self.styles.border = ("round", theme.variables.get("border", theme.background))
        header = self.query_one("#preview-header", Static)
        header.styles.color = theme.foreground
        job = self.query_one("#preview-job", Static)
        job.styles.background = theme.panel
        job.styles.color = theme.foreground
        status = self.query_one("#preview-status", Static)
        status.styles.color = theme.success
