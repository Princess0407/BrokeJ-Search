"""Shared onboarding visual frame: the seven-dot progress indicator and step
label every onboarding screen renders at its top, matching the approved
design's `dotRow`/`currentStepLabel`. Centralized here so every step uses the
exact same frame (completed/active/upcoming dot states, step label) instead
of each screen hand-rolling its own — and so the step order/labels used by
the indicator and the onboarding dispatcher (`onboarding.py`) can never drift
apart.
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Static

# The seven steps from the approved design, in order. This is the single
# source of truth for step count/order — `onboarding.py`'s `_STEP_ORDER`
# imports this list rather than redeclaring it.
STEP_ORDER: list[str] = [
    "welcome",
    "theme",
    "provider",
    "resume",
    "profile_review",
    "preferences",
    "sources",
]

STEP_LABELS: dict[str, str] = {
    "welcome": "Welcome",
    "theme": "Theme",
    "provider": "AI Providers",
    "resume": "Resume Import",
    "profile_review": "Profile Review",
    "preferences": "Job Preferences",
    "sources": "Integrations",
}


class StepIndicator(Static):
    """The CAIRN wordmark, a seven-dot row (filled for completed steps, bold
    accent for the active one, dim for upcoming), and the active step's
    label — all driven by theme tokens so it repaints immediately on a theme
    change, never a hardcoded color."""

    DEFAULT_CSS = """
    StepIndicator { height: auto; width: 100%; align: center top; margin-bottom: 1; }
    StepIndicator #step-wordmark { color: $text-muted; text-align: center; width: 100%; }
    StepIndicator #step-dots { align: center middle; height: 1; margin-top: 1; width: 100%; }
    StepIndicator .dot { width: 3; height: 1; content-align: center middle; }
    StepIndicator .dot-done { color: $success; }
    StepIndicator .dot-active { color: $accent; text-style: bold; }
    StepIndicator .dot-upcoming { color: $text-muted; }
    StepIndicator #step-label {
        color: $secondary; margin-top: 1; text-style: bold; text-align: center; width: 100%;
    }
    """

    def __init__(self, step: str) -> None:
        super().__init__()
        if step not in STEP_ORDER:
            raise AssertionError(f"unknown onboarding step {step!r}")
        self._step = step

    def compose(self) -> ComposeResult:
        yield Static("CAIRN · workspace setup", id="step-wordmark")
        with Horizontal(id="step-dots"):
            active_index = STEP_ORDER.index(self._step)
            for i in range(len(STEP_ORDER)):
                if i < active_index:
                    state = "dot-done"
                elif i == active_index:
                    state = "dot-active"
                else:
                    state = "dot-upcoming"
                yield Static("●", classes=f"dot {state}")
        yield Static(STEP_LABELS[self._step].upper(), id="step-label")
