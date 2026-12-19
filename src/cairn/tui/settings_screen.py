"""Settings: theme selection with a dissolve-based `OLDNAME -> NEWNAME`
transition, reusing the exact same engine as the startup splash.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, ClassVar, cast

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import ModalScreen, Screen
from textual.timer import Timer
from textual.widgets import Button, DataTable, Static

from cairn.tui.dissolve import HOLD, TRANS, dissolve, fits_at_width
from cairn.tui.onboarding_frame import StepIndicator
from cairn.tui.splash import animation_enabled
from cairn.tui.theme import CAIRN_THEMES, display_name
from cairn.tui.workspace import load_workspace_config, save_workspace_config

if TYPE_CHECKING:
    from cairn.tui.app import CairnApp

_FPS = 20


def _app(screen: Screen[Any]) -> CairnApp:
    return cast("CairnApp", screen.app)


class ThemeTransitionScreen(ModalScreen[None]):
    """Plays `OLDNAME -> NEWNAME` once, then calls `on_done` and dismisses.
    Skippable on any key; never blocks the theme change itself from applying."""

    DEFAULT_CSS = """
    ThemeTransitionScreen { align: center middle; background: $background; }
    #transition-text { color: $accent; text-align: center; width: auto; }
    """

    def __init__(self, old_name: str, new_name: str, on_done: Callable[[], None]) -> None:
        super().__init__()
        self._words = [old_name.upper(), new_name.upper()]
        self._on_done = on_done
        self._t = 0.0
        self._timer: Timer | None = None
        self._done = False

    def compose(self) -> ComposeResult:
        yield Static(id="transition-text")

    def on_mount(self) -> None:
        width = max(self.app.size.width, 20)
        height = max(self.app.size.height, 8)
        if not animation_enabled() or not fits_at_width(self._words, width, height - 4):
            self._finish()
            return
        self._frame = dissolve(self._words, cols=width, rows=max(height - 4, 8))
        self._timer = self.set_interval(1 / _FPS, self._tick)

    def _tick(self) -> None:
        if self._done:
            return
        self._t += 1 / _FPS
        if self._t >= (HOLD + TRANS) + 0.3:
            self._finish()
            return
        self.query_one("#transition-text", Static).update(self._frame(self._t))

    def _finish(self) -> None:
        if self._done:
            return
        self._done = True
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        self._on_done()
        self.dismiss()

    def on_key(self, _event: object) -> None:
        self._finish()

    def on_unmount(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None


class SettingsScreen(Screen[None]):
    """Theme selection, persisted to the local workspace config. When
    `on_continue` is given (reused as onboarding's "choose a theme" step),
    `escape` is replaced by a "Continue" button that advances onboarding
    instead of popping back to a dashboard that doesn't exist yet."""

    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        Binding("escape", "app.pop_screen", "Back"),
    ]

    def __init__(self, on_continue: Callable[[], None] | None = None) -> None:
        super().__init__()
        self._on_continue = on_continue

    def compose(self) -> ComposeResult:
        if self._on_continue is not None:
            yield StepIndicator("theme")
        yield Static("Settings — Theme", classes="section-title")
        table: DataTable[str] = DataTable(id="theme_table", cursor_type="row")
        table.add_columns("Theme")
        yield table
        if self._on_continue is not None:
            yield Button("Continue →", id="continue_onboarding", variant="success")

    def on_mount(self) -> None:
        self.query_one("#theme_table", DataTable).focus()
        self._populate()

    def _populate(self) -> None:
        table = self.query_one("#theme_table", DataTable)
        table.clear()
        current = _app(self).theme
        for theme in CAIRN_THEMES:
            marker = "✓ " if theme.name == current else "  "
            table.add_row(f"{marker}{display_name(theme.name)}", key=theme.name)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        app = _app(self)
        new_name = str(event.row_key.value)
        old_name = app.theme
        if new_name == old_name:
            return

        def apply_theme() -> None:
            app.theme = new_name
            config = load_workspace_config(app.runtime.settings)
            config.theme = new_name
            save_workspace_config(app.runtime.settings, config)
            self._populate()

        app.push_screen(ThemeTransitionScreen(old_name, new_name, on_done=apply_theme))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "continue_onboarding" and self._on_continue is not None:
            self._on_continue()
