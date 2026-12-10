from __future__ import annotations

import time
from collections.abc import Callable
from typing import Literal

from cairn.core.exceptions import CircuitOpenError

State = Literal["closed", "open", "half_open"]


class CircuitBreaker:
    """Per-provider circuit breaker. Opens after `failure_threshold` consecutive
    failures; after `reset_after_seconds` it allows one trial call (half-open);
    success closes it, failure reopens it and restarts the timer."""

    def __init__(
        self,
        failure_threshold: int = 3,
        reset_after_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.reset_after_seconds = reset_after_seconds
        self._clock = clock
        self._failures = 0
        self._state: State = "closed"
        self._opened_at: float | None = None

    @property
    def state(self) -> State:
        if self._state == "open" and self._opened_at is not None:
            if self._clock() - self._opened_at >= self.reset_after_seconds:
                return "half_open"
        return self._state

    def before_call(self) -> None:
        if self.state == "open":
            raise CircuitOpenError("Circuit open for this provider; try again later")

    def record_success(self) -> None:
        self._failures = 0
        self._state = "closed"
        self._opened_at = None

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._state = "open"
            self._opened_at = self._clock()
