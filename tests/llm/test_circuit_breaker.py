from __future__ import annotations

import pytest

from cairn.core.exceptions import CircuitOpenError
from cairn.llm.circuit_breaker import CircuitBreaker


def test_half_open_after_reset_timeout() -> None:
    now = [0.0]
    breaker = CircuitBreaker(failure_threshold=1, reset_after_seconds=10, clock=lambda: now[0])
    breaker.record_failure()
    assert breaker.state == "open"
    with pytest.raises(CircuitOpenError):
        breaker.before_call()
    now[0] = 10.0
    assert breaker.state == "half_open"
    breaker.before_call()  # half-open allows one trial call through


def test_stays_open_before_reset_timeout() -> None:
    now = [0.0]
    breaker = CircuitBreaker(failure_threshold=1, reset_after_seconds=10, clock=lambda: now[0])
    breaker.record_failure()
    now[0] = 5.0
    with pytest.raises(CircuitOpenError):
        breaker.before_call()
