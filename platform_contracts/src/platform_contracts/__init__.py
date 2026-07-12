"""Small, dependency-free schemas and enums shared across the platform.

No runtime logic. If you're about to add a function that *does* something,
it belongs in ``benchmark_lab`` (or another consuming package), not here.
"""

from __future__ import annotations

from .benchmark import (
    BenchmarkIndex,
    BenchmarkIndexEntry,
    BenchmarkMetadata,
    BenchmarkStatus,
    ValidationRecord,
    is_valid_transition,
)
from .ground_truth import Difficulty, GroundTruth, GroundTruthStatus, MarketType
from .strategy_maturity import StrategyMaturity

__all__ = [
    "BenchmarkStatus",
    "is_valid_transition",
    "BenchmarkMetadata",
    "ValidationRecord",
    "BenchmarkIndexEntry",
    "BenchmarkIndex",
    "GroundTruth",
    "GroundTruthStatus",
    "MarketType",
    "Difficulty",
    "StrategyMaturity",
]

__version__ = "0.1.0"
