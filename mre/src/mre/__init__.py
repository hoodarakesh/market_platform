"""Market Replay Engine — public surface for M0.

Later milestones will extend ``__all__`` with the ``ReplayEngine`` API,
timeline helpers, reports, comparisons, and exporters. M0 exposes only the
contracts, config, clock, and strategy Protocol.
"""

from __future__ import annotations

import logging

from .clock import ReplayClock, Stopwatch
from .config import MREConfig, load_config
from .context import ReplayContext
from .contracts import (
    Bookmark,
    ComparisonSummary,
    DecisionTrace,
    EvaluationTrace,
    FeatureChange,
    FieldChange,
    LayerContributionChange,
    LayerTrace,
    ReplayBenchmarks,
    ReplayConfig,
    ReplayEvent,
    ReplayEventKind,
    ReplayHealthReport,
    ReplayKnowledge,
    ReplayManifest,
    ReplayMode,
    ReplayResult,
    ReplaySummary,
    ReplayTimeline,
    SessionClass,
    SnapshotDiff,
    StageBenchmark,
)
from .errors import (
    BookmarkError,
    FrozenNamespaceViolationError,
    FutureLeakageError,
    MREConfigError,
    MREError,
    PointInTimeViolationError,
    ReplayStateError,
)
from .manifest import build_manifest
from .strategy import StrategyPlugin

__all__ = [
    # Clock
    "ReplayClock",
    "Stopwatch",
    # Config
    "MREConfig",
    "load_config",
    # Context
    "ReplayContext",
    # Contracts
    "ReplayConfig",
    "ReplayEvent",
    "ReplayEventKind",
    "ReplayMode",
    "SessionClass",
    "ReplayTimeline",
    "ReplayResult",
    "ReplayManifest",
    "ReplaySummary",
    "ReplayHealthReport",
    "ReplayBenchmarks",
    "StageBenchmark",
    "ReplayKnowledge",
    "Bookmark",
    "DecisionTrace",
    "EvaluationTrace",
    "LayerTrace",
    "SnapshotDiff",
    "FieldChange",
    "FeatureChange",
    "LayerContributionChange",
    "ComparisonSummary",
    # Manifest
    "build_manifest",
    # Strategy
    "StrategyPlugin",
    # Errors
    "MREError",
    "MREConfigError",
    "PointInTimeViolationError",
    "FrozenNamespaceViolationError",
    "FutureLeakageError",
    "BookmarkError",
    "ReplayStateError",
]

logging.getLogger(__name__).addHandler(logging.NullHandler())

__version__ = "0.1.0"
