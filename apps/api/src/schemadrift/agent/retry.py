"""Bounded async retry with exponential backoff and jitter (FR-022).

Retries only failures that :func:`classify_failure`-style classification marks as
``retryable``. Terminal failures run exactly once and propagate unchanged. A call
is bounded by both a per-call timeout and an overall deadline; exceeding either
raises a typed error (:class:`RetryExhausted` or :class:`OverallDeadlineExceeded`).
The policy is immutable and its RNG is injectable so backoff is deterministic in
tests.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from schemadrift.agent.errors import FailureClass

__all__ = [
    "OverallDeadlineExceeded",
    "RetryError",
    "RetryExhausted",
    "RetryPolicy",
    "run_with_retry",
]

_DEFAULT_MAX_ATTEMPTS = 3


class RetryError(RuntimeError):
    """Base class for bounded-retry failures."""


class RetryExhausted(RetryError):
    """Raised when a retryable failure persists beyond the attempt budget."""


class OverallDeadlineExceeded(RetryError):
    """Raised when the overall retry deadline is reached before success."""


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = _DEFAULT_MAX_ATTEMPTS
    base_delay_s: float = 0.5
    max_delay_s: float = 8.0
    per_call_timeout_s: float | None = 30.0
    overall_timeout_s: float | None = 120.0
    rng: random.Random = field(default_factory=random.Random, compare=False)

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if self.base_delay_s < 0 or self.max_delay_s < 0:
            raise ValueError("delays must be non-negative")
        if self.max_delay_s < self.base_delay_s:
            raise ValueError("max_delay_s must be >= base_delay_s")

    def jitter_seconds(self) -> float:
        jitter: float = self.rng.uniform(0.0, self.max_delay_s)
        return jitter

    def backoff_delay(self, retry_index: int) -> float:
        exponential = self.base_delay_s * (1 << (retry_index - 1))
        capped = min(exponential, self.max_delay_s)
        return min(self.max_delay_s, capped + self.jitter_seconds())


def _effective_timeout(per_call: float | None, remaining: float | None) -> float | None:
    if per_call is None:
        return remaining
    if remaining is None:
        return per_call
    return min(per_call, remaining)


async def run_with_retry[T](
    fn: Callable[[], Awaitable[T]],
    policy: RetryPolicy,
    classify: Callable[[Exception], FailureClass],
) -> T:
    loop = asyncio.get_running_loop()
    overall_deadline: float | None = None
    if policy.overall_timeout_s is not None:
        overall_deadline = loop.time() + policy.overall_timeout_s

    attempt = 0
    while True:
        attempt += 1

        remaining: float | None = None
        if overall_deadline is not None:
            remaining = overall_deadline - loop.time()
            if remaining <= 0:
                raise OverallDeadlineExceeded("overall retry deadline exceeded")

        timeout = _effective_timeout(policy.per_call_timeout_s, remaining)
        last_error: Exception
        try:
            return await asyncio.wait_for(fn(), timeout=timeout)
        except TimeoutError as exc:
            last_error = exc
            failure = classify(exc)
        except Exception as exc:
            last_error = exc
            failure = classify(exc)

        if not failure.retryable:
            raise last_error

        if attempt >= policy.max_attempts:
            raise RetryExhausted(
                f"retryable failure persisted after {attempt} attempts"
            ) from last_error

        delay = policy.backoff_delay(attempt)
        if overall_deadline is not None:
            remaining = overall_deadline - loop.time()
            if remaining <= 0:
                raise OverallDeadlineExceeded("overall retry deadline exceeded")
            delay = min(delay, remaining)
        await asyncio.sleep(delay)
