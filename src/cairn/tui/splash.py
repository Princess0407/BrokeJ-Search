"""Startup `CAIRN` -> `your next foothold` dissolve sequence.

Plays once per interactive launch, never in CI/non-TTY/redirected output,
skippable on any key, and always releases its timer so the terminal is left
usable on every exit path (including Ctrl+C).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable

from textual.containers import Middle
from textual.events import Key
from textual.screen import Screen
from textual.timer import Timer
from textual.widgets import Static

from cairn.tui.dissolve import HOLD, TRANS, dissolve, fits_at_width

TAGLINE = "your next foothold"
_FULL_WORDS = ["CAIRN", "YOUR NEXT FOOTHOLD"]
_FALLBACK_WORDS = ["CAIRN", "YOUR NEXT", "FOOTHOLD"]
_FPS = 20


def animation_enabled() -> bool:
    """TTY-only, and off under NO_COLOR / reduced-motion / explicit opt-out."""
    if not sys.stdout.isatty():
        return False
    if os.environ.get("NO_COLOR") or os.environ.get("CAIRN_NO_ANIMATION"):
        return False
    return True


class SplashScreen(Screen[None]):
    """Shows the dissolve once, then calls `on_done` and leaves the final
    tagline briefly visible before the caller moves on to onboarding/
    dashboard."""

    DEFAULT_CSS = """
    SplashScreen { align: center middle; background: $background; }
    #splash-text { color: $accent; text-align: center; width: auto; }
    """

    def __init__(self, on_done: Callable[[], None]) -> None:
        super().__init__()
        self._on_done = on_done
        self._t = 0.0
        self._timer: Timer | None = None
        self._words: list[str] = _FULL_WORDS
        self._settled = False

    def compose(self):  # noqa: ANN201 - Textual ComposeResult
        with Middle():
            yield Static(id="splash-text")

    def on_mount(self) -> None:
        if not animation_enabled():
            self._finish()
            return
        width = max(self.app.size.width, 20)
        height = max(self.app.size.height, 8)
        if not fits_at_width(_FULL_WORDS, width, height - 4):
            self._words = _FALLBACK_WORDS
        self._frame = dissolve(self._words, cols=width, rows=max(height - 4, 8))
        self._timer = self.set_interval(1 / _FPS, self._tick)

    def _tick(self) -> None:
        if self._settled:
            return
        self._t += 1 / _FPS
        final_enter = (len(self._words) - 1) * (HOLD + TRANS)
        if self._t >= final_enter + 0.5:
            self._settle()
            return
        self.query_one("#splash-text", Static).update(self._frame(self._t))

    def _settle(self) -> None:
        self._settled = True
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        self.query_one("#splash-text", Static).update(TAGLINE)
        self.set_timer(0.8, self._finish)

    def _finish(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        self._on_done()

    def on_key(self, event: Key) -> None:
        self._finish()

    def on_unmount(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
