"""Shared fixtures for the benchmark_lab test suite."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from benchmark_lab.clock import Clock
from benchmark_lab.dataset.paths import BenchmarkPaths


class FixedClock(Clock):
    """A ``Clock`` stub returning a fixed instant -- never the wall clock."""

    def __init__(self, when: datetime | None = None) -> None:
        self._when = when or datetime(2026, 7, 11, 10, 15, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self._when


@pytest.fixture
def fixed_clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def dataset_root(tmp_path: Path) -> Path:
    root = tmp_path / "market_benchmark"
    root.mkdir()
    return root


@pytest.fixture
def paths(dataset_root: Path) -> BenchmarkPaths:
    p = BenchmarkPaths(dataset_root)
    p.ensure_scaffold()
    return p
