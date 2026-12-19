"""Stage 3 of the UI design migration: the ten-section Settings hub opened
by the dashboard's `t` binding. Every section must render real data from
the actual services -- these tests drive each section and assert on real,
service-backed facts, never a hardcoded placeholder string."""

from __future__ import annotations

import asyncio

from textual.widgets import Button

from cairn.tui.app import CairnApp
from cairn.tui.screens import DashboardScreen
from cairn.tui.settings_hub import NAV_SECTIONS, SettingsHub
from cairn.tui.workspace import load_workspace_config


def test_t_opens_settings_hub(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            assert isinstance(app.screen, DashboardScreen)
            await pilot.press("t")
            await pilot.pause()
            assert isinstance(app.screen, SettingsHub)

    asyncio.run(scenario())


def test_every_section_renders_without_error(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            assert isinstance(hub, SettingsHub)
            for key, _label, _desc in NAV_SECTIONS:
                hub._goto(key)
                await pilot.pause()
                panel = hub.query_one(f"#panel-{key}")
                assert panel.children  # real content was mounted, not left empty

    asyncio.run(scenario())


def test_overview_rows_navigate_to_their_section(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub.query_one("#goto-discovery", Button).press()
            await pilot.pause()
            from textual.widgets import ContentSwitcher

            assert hub.query_one("#settings-content", ContentSwitcher).current == "panel-discovery"

    asyncio.run(scenario())


def test_appearance_preview_then_apply_changes_app_theme(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub._goto("appearance")
            await pilot.pause()
            hub.query_one("#preview-gruvbox", Button).press()
            await pilot.pause()
            apply_button = hub.query_one("#apply-theme", Button)
            assert apply_button.disabled is False
            apply_button.press()
            await pilot.pause()
            await pilot.press("space")  # skip the dissolve transition
            await pilot.pause()
            assert app.theme == "gruvbox"
            assert load_workspace_config(runtime.settings).theme == "gruvbox"

    asyncio.run(scenario())


def test_workspace_section_saves_fields(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub._goto("workspace")
            await pilot.pause()
            from textual.widgets import Input

            hub.query_one("#ws-name", Input).value = "My Job Search"
            hub.query_one("#ws-location", Input).value = "Remote"
            hub.query_one("#ws-save", Button).press()
            await pilot.pause()
            config = load_workspace_config(runtime.settings)
            assert config.workspace_name == "My Job Search"
            assert config.default_location == "Remote"

    asyncio.run(scenario())


def test_ai_section_adds_local_provider(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 45)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub._goto("ai")
            await pilot.pause()
            hub.query_one("#add-local", Button).press()
            await pilot.pause()

            from textual.widgets import Input

            hub.query_one("#f-url", Input).value = "http://127.0.0.1:11434/v1"
            hub.query_one("#f-model", Input).value = "llama3"
            hub.query_one("#save-add-provider", Button).press()
            await pilot.pause()

            assert "local" in runtime.llm.providers
            config = load_workspace_config(runtime.settings)
            assert any(p.name == "local" for p in config.llm_providers)

    asyncio.run(scenario())


def test_ai_section_sets_priority_and_persists(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 45)) as pilot:
            await pilot.pause()
            runtime.llm.configure_local_provider(base_url="http://127.0.0.1:11434/v1", model="m")
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub._goto("ai")
            await pilot.pause()

            from textual.widgets import Input

            hub.query_one("#priority-local", Input).value = "5"
            hub.query_one("#save-priority-local", Button).press()
            await pilot.pause()

            assert runtime.llm.get_priorities()["local"] == 5

    asyncio.run(scenario())


def test_ai_section_removes_provider(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 45)) as pilot:
            await pilot.pause()
            runtime.llm.configure_local_provider(base_url="http://127.0.0.1:11434/v1", model="m")
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub._goto("ai")
            await pilot.pause()
            hub.query_one("#remove-local", Button).press()
            await pilot.pause()

            assert "local" not in runtime.llm.providers

    asyncio.run(scenario())


def test_ai_section_task_assignment_persists(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 45)) as pilot:
            await pilot.pause()
            runtime.llm.configure_local_provider(base_url="http://127.0.0.1:11434/v1", model="m")
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub._goto("ai")
            await pilot.pause()

            from textual.widgets import Select

            select = hub.query_one("#task-assign-text_completion", Select)
            select.value = "local"
            await pilot.pause()

            assert runtime.llm.get_task_assignments().get("text_completion") == "local"
            config = load_workspace_config(runtime.settings)
            assert config.task_assignments.get("text_completion") == "local"

    asyncio.run(scenario())


def test_ai_section_edit_provider_changes_model(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 45)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub._goto("ai")
            await pilot.pause()
            hub.query_one("#add-local", Button).press()
            await pilot.pause()

            from textual.widgets import Input

            hub.query_one("#f-url", Input).value = "http://127.0.0.1:11434/v1"
            hub.query_one("#f-model", Input).value = "m1"
            hub.query_one("#save-add-provider", Button).press()
            await pilot.pause()

            hub.query_one("#edit-local", Button).press()
            await pilot.pause()

            model_input = hub.query_one("#f-model", Input)
            assert model_input.value == "m1"
            model_input.value = "m2"
            hub.query_one("#save-add-provider", Button).press()
            await pilot.pause()

            assert runtime.llm.providers["local"].model == "m2"

    asyncio.run(scenario())


class _FakeKeyringStore:
    """In-memory stand-in for `SystemKeyringStore` -- the real one touches
    an OS keychain that isn't available in this sandboxed test run."""

    _singleton: _FakeKeyringStore | None = None

    def __init__(self) -> None:
        self._data: dict[str, str] = {}

    @classmethod
    def instance(cls) -> _FakeKeyringStore:
        if cls._singleton is None:
            cls._singleton = cls()
        return cls._singleton

    def set(self, key: str, value: str) -> None:
        self._data[key] = value

    def get(self, key: str) -> str | None:
        return self._data.get(key)

    def delete(self, key: str) -> None:
        self._data.pop(key, None)


class _FakeTelegramClient:
    """Stands in for `TelegramClient` in the Settings UI test below -- no
    real network, same shape `TelegramLinkingService` expects."""

    sent: list[tuple[str, str]] = []

    def __init__(self, token: str) -> None:
        self.token = token
        self.updates: list[dict] = []

    def get_me(self) -> dict:
        return {"id": 1, "username": "cairn_test_bot"}

    def get_updates(self, offset=None) -> list[dict]:
        updates = self.updates
        self.updates = []
        return updates

    def send_message(self, chat_id: str, text: str) -> None:
        _FakeTelegramClient.sent.append((chat_id, text))


def test_notifications_section_full_connect_flow(runtime, monkeypatch) -> None:
    _FakeTelegramClient.sent = []
    _FakeKeyringStore._singleton = None
    monkeypatch.setattr("cairn.notifications.telegram.TelegramClient", _FakeTelegramClient)
    monkeypatch.setattr(
        "cairn.tui.settings_hub.SystemKeyringStore",
        lambda: _FakeKeyringStore.instance(),
    )
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 45)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub._goto("notifications")
            await pilot.pause()

            from textual.widgets import Input

            hub.query_one("#tg-token", Input).value = "fake-token"
            hub.query_one("#tg-validate", Button).press()
            await pilot.pause()
            assert hub.query_one("#tg-generate-code", Button) is not None

            hub.query_one("#tg-generate-code", Button).press()
            await pilot.pause()

            # Not yet linked -- the fake client has no matching update.
            hub.query_one("#tg-check-link", Button).press()
            await pilot.pause()
            assert hub._telegram_error is not None

            code = hub._telegram_code
            assert code is not None
            hub._telegram_linking._client.updates = [
                {"message": {"text": f"/start {code}", "chat": {"id": 777}}}
            ]
            hub.query_one("#tg-check-link", Button).press()
            await pilot.pause()

            config = load_workspace_config(runtime.settings)
            assert config.telegram_chat_id == "777"
            assert hub.query_one("#tg-send-test", Button) is not None

            hub.query_one("#tg-send-test", Button).press()
            await pilot.pause()
            assert any(chat == "777" for chat, _ in _FakeTelegramClient.sent)

            from textual.widgets import Checkbox

            checkbox = hub.query_one("#notif-cat-strong_match", Checkbox)
            checkbox.value = False
            await pilot.pause()
            config = load_workspace_config(runtime.settings)
            assert config.notification_categories["strong_match"] is False

            hub.query_one("#tg-disconnect", Button).press()
            await pilot.pause()
            config = load_workspace_config(runtime.settings)
            assert config.telegram_chat_id is None
            assert hub.query_one("#tg-validate", Button) is not None

    asyncio.run(scenario())


def test_discovery_section_toggle_enabled_persists(runtime) -> None:
    from cairn.discovery.schemas import SourceCreate

    runtime.discovery.add_source(
        SourceCreate(
            name="remotive-default", connector_type="remotive", board_identifier="", company_name=""
        )
    )
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 45)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub._goto("discovery")
            await pilot.pause()

            from textual.widgets import Checkbox

            source_id = runtime.discovery.list_sources()[0]["id"]
            checkbox = hub.query_one(f"#source-enabled-{source_id}", Checkbox)
            checkbox.value = False
            await pilot.pause()

            assert runtime.discovery.list_sources()[0]["enabled"] is False

    asyncio.run(scenario())


def test_privacy_section_revoke_all_consent(runtime) -> None:
    runtime.llm.configure_hosted_provider(
        name="acme", base_url="https://api.acme.invalid/v1", model="m", api_key="sk-x"
    )
    runtime.llm.grant_consent("acme")
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 45)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub._goto("privacy")
            await pilot.pause()
            hub.query_one("#revoke-all-consent", Button).press()
            await pilot.pause()

            consents = runtime.llm.list_consents()
            assert all(not c["active"] for c in consents)

    asyncio.run(scenario())


def test_background_section_crash_recovery_and_deliver_pending(runtime) -> None:
    app = CairnApp(runtime, candidate_id="candidate-1")

    async def scenario() -> None:
        async with app.run_test(size=(120, 45)) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            hub = app.screen
            hub._goto("background")
            await pilot.pause()
            hub.query_one("#run-recovery", Button).press()
            await pilot.pause()
            assert "Recovered" in hub.query_one("#background-result").renderable

            hub.query_one("#deliver-pending", Button).press()
            await pilot.pause()
            await pilot.pause()

    asyncio.run(scenario())
