import asyncio
import random

import pytest

from schemadrift.agent.errors import FailureCategory, FailureClass, classify_failure
from schemadrift.agent.retry import (
    OverallDeadlineExceeded,
    RetryExhausted,
    RetryPolicy,
    run_with_retry,
)


def classify(exc: Exception) -> FailureClass:
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return classify_failure(FailureCategory.CONNECTION)
    return classify_failure(FailureCategory.VALIDATION)


def _policy(**overrides: object) -> RetryPolicy:
    defaults: dict[str, object] = {
        "base_delay_s": 0.0,
        "max_delay_s": 0.0,
        "per_call_timeout_s": 1.0,
        "overall_timeout_s": 5.0,
        "rng": random.Random(0),
    }
    defaults.update(overrides)
    return RetryPolicy(**defaults)  # type: ignore[arg-type]


def test_success_returns_value() -> None:
    async def scenario() -> str:
        async def fn() -> str:
            return "ok"

        return await run_with_retry(fn, _policy(), classify)

    assert asyncio.run(scenario()) == "ok"


def test_persistent_transient_is_bounded_to_three_attempts() -> None:
    attempts = 0

    async def scenario() -> None:
        nonlocal attempts

        async def fn() -> None:
            nonlocal attempts
            attempts += 1
            raise ConnectionError("boom")

        with pytest.raises(RetryExhausted):
            await run_with_retry(fn, _policy(), classify)

    asyncio.run(scenario())
    assert attempts <= 3
    assert attempts == 3


def test_terminal_failure_runs_once_and_propagates() -> None:
    attempts = 0
    error = ValueError("terminal")

    async def scenario() -> None:
        nonlocal attempts

        async def fn() -> None:
            nonlocal attempts
            attempts += 1
            raise error

        with pytest.raises(ValueError) as excinfo:
            await run_with_retry(fn, _policy(), classify)
        assert excinfo.value is error

    asyncio.run(scenario())
    assert attempts == 1


def test_transient_then_success_recovers() -> None:
    attempts = 0

    async def scenario() -> str:
        nonlocal attempts

        async def fn() -> str:
            nonlocal attempts
            attempts += 1
            if attempts < 2:
                raise ConnectionError("later")
            return "recovered"

        return await run_with_retry(fn, _policy(), classify)

    assert asyncio.run(scenario()) == "recovered"
    assert attempts == 2


def test_per_call_timeout_is_honored() -> None:
    attempts = 0

    async def scenario() -> float:
        nonlocal attempts

        async def fn() -> None:
            nonlocal attempts
            attempts += 1
            await asyncio.sleep(5.0)

        policy = _policy(per_call_timeout_s=0.05, overall_timeout_s=5.0)
        loop = asyncio.get_running_loop()
        start = loop.time()
        with pytest.raises(RetryExhausted):
            await run_with_retry(fn, policy, classify)
        return loop.time() - start

    elapsed = asyncio.run(scenario())
    assert attempts == 3
    assert elapsed < 1.0


def test_overall_deadline_is_honored() -> None:
    attempts = 0

    async def scenario() -> float:
        nonlocal attempts

        async def fn() -> None:
            nonlocal attempts
            attempts += 1
            await asyncio.sleep(5.0)

        policy = _policy(per_call_timeout_s=5.0, overall_timeout_s=0.1)
        loop = asyncio.get_running_loop()
        start = loop.time()
        with pytest.raises(OverallDeadlineExceeded):
            await run_with_retry(fn, policy, classify)
        return loop.time() - start

    elapsed = asyncio.run(scenario())
    assert attempts == 1
    assert elapsed < 1.0


def test_jitter_is_bounded_within_max_delay() -> None:
    policy = RetryPolicy(base_delay_s=0.1, max_delay_s=0.5, rng=random.Random(123))

    for _ in range(1000):
        jitter = policy.jitter_seconds()
        assert 0.0 <= jitter <= policy.max_delay_s

    for retry_index in range(1, 6):
        delay = policy.backoff_delay(retry_index)
        assert 0.0 <= delay <= policy.max_delay_s
