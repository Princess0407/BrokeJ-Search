"""Cairn TUI: a Textual front end that calls only through the existing
application services on `Runtime` — it never issues SQL or reimplements
domain logic (ADR-001). No screen here ever submits an application; the only
route to `submitted` is the explicit, separately-confirmed action wired to
`ApplicationService.confirm_submitted`.
"""

from __future__ import annotations

import argparse
import os

from textual.app import App

from cairn.llm.credential_store import SystemKeyringStore
from cairn.runtime import Runtime, create_runtime
from cairn.tui.onboarding import start_onboarding
from cairn.tui.provider_sync import apply_persisted_providers
from cairn.tui.screens import DashboardScreen
from cairn.tui.splash import SplashScreen, animation_enabled
from cairn.tui.telegram_sync import apply_persisted_telegram
from cairn.tui.theme import CAIRN_THEMES, DEFAULT_THEME_NAME, register_all
from cairn.tui.workspace import load_workspace_config


class CairnApp(App[None]):
    """Entry screen is the job dashboard; everything else is reached from it."""

    CSS = """
    .error { color: $error; }
    .muted { color: $text-muted; }
    .section-title { text-style: bold underline; margin-top: 1; }
    """
    BINDINGS = [("q", "quit", "Quit")]

    def __init__(
        self,
        runtime: Runtime,
        candidate_id: str,
        show_splash: bool = False,
        show_onboarding: bool = False,
    ) -> None:
        super().__init__()
        self.runtime = runtime
        self.candidate_id = candidate_id
        self.show_splash = show_splash
        self.show_onboarding = show_onboarding
        register_all(self)
        workspace_config = load_workspace_config(runtime.settings)
        known_names = {theme.name for theme in CAIRN_THEMES}
        self.theme = (
            workspace_config.theme if workspace_config.theme in known_names else DEFAULT_THEME_NAME
        )
        apply_persisted_providers(runtime.llm, workspace_config)
        apply_persisted_telegram(runtime.notifications, workspace_config, SystemKeyringStore())

    def on_mount(self) -> None:
        def land_on_dashboard() -> None:
            self.pop_screen()
            self.push_screen(DashboardScreen())

        def after_splash() -> None:
            if self.show_onboarding:
                self.pop_screen()
                start_onboarding(self, on_finished=land_on_dashboard)
            else:
                land_on_dashboard()

        if self.show_splash:
            self.push_screen(SplashScreen(on_done=after_splash))
        elif self.show_onboarding:
            start_onboarding(self, on_finished=land_on_dashboard)
        else:
            self.push_screen(DashboardScreen())


def run() -> None:
    parser = argparse.ArgumentParser(prog="cairn-tui")
    parser.add_argument(
        "--candidate",
        default=os.environ.get("CAIRN_CANDIDATE_ID"),
        help="Candidate id to operate as (or set CAIRN_CANDIDATE_ID).",
    )
    args = parser.parse_args()
    if not args.candidate:
        parser.error("--candidate is required (or set CAIRN_CANDIDATE_ID)")
    runtime = create_runtime()
    onboarding_pending = not load_workspace_config(runtime.settings).onboarding_complete
    CairnApp(
        runtime,
        args.candidate,
        show_splash=animation_enabled(),
        show_onboarding=onboarding_pending,
    ).run()


if __name__ == "__main__":
    run()
