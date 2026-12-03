from __future__ import annotations

import pytest

_SEEDS: tuple[int, ...] = (0, 1, 2, 3, 42, 2026)


@pytest.fixture
def seeds() -> tuple[int, ...]:
    return _SEEDS
