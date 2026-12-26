"""Circuit breaker and respectful exponential backoff with Retry-After support."""
from __future__ import annotations

import random
import time
from enum import StrEnum


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """Protects provider endpoints and local resources from uncontrolled retry loops."""

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout_seconds: float = 120.0,
        max_backoff_seconds: float = 300.0,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self.max_backoff_seconds = max_backoff_seconds
        self.state = CircuitState.CLOSED
        self.consecutive_failures = 0
        self.opened_at: float | None = None
        self.next_retry_at: float = 0.0

    def allow_request(self, now: float | None = None) -> bool:
        t = time.monotonic() if now is None else now
        if t < self.next_retry_at:
            return False
        if self.state == CircuitState.OPEN:
            assert self.opened_at is not None
            if (t - self.opened_at) >= self.recovery_timeout_seconds:
                self.state = CircuitState.HALF_OPEN
                return True
            return False
        return True

    def record_success(self) -> None:
        self.state = CircuitState.CLOSED
        self.consecutive_failures = 0
        self.opened_at = None
        self.next_retry_at = 0.0

    def record_failure(self, retry_after_seconds: float | None = None, now: float | None = None) -> float:
        t = time.monotonic() if now is None else now
        self.consecutive_failures += 1

        if retry_after_seconds is not None:
            delay = min(self.max_backoff_seconds, max(1.0, retry_after_seconds))
        else:
            base = min(self.max_backoff_seconds, 5.0 * (2 ** min(self.consecutive_failures - 1, 6)))
            delay = base + random.uniform(0.0, min(3.0, base * 0.15))

        self.next_retry_at = t + delay

        if self.consecutive_failures >= self.failure_threshold:
            self.state = CircuitState.OPEN
            self.opened_at = t
        return round(delay, 2)

    def snapshot(self) -> dict[str, object]:
        return {
            "state": self.state.value,
            "consecutive_failures": self.consecutive_failures,
            "failure_threshold": self.failure_threshold,
            "cooldown_remaining_seconds": max(0.0, round(self.next_retry_at - time.monotonic(), 1)),
        }
