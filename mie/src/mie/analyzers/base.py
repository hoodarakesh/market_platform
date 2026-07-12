"""DI seams for MIE layers.

Every analyzer is a ``Protocol`` with a single ``analyze()`` method returning a
``LayerResult``. Concrete implementations land in M2+.

Determinism contract: given the same store snapshot, config, and prior context,
``analyze()`` must return byte-identical results.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from ..contracts import (
    AssetProfile,
    MarketBias,
    MarketRegime,
    MarketStructure,
    RegimeTransition,
    SessionPhase,
    TrendStrength,
    Volatility,
)

if TYPE_CHECKING:
    from ..config import MIEConfig
    from ..contracts import MarketSnapshot
    from ..feature_store.protocol import MarketFeatureStore


@dataclass(frozen=True)
class AnalyzerContext:
    """Read-only context threaded through the pipeline.

    Carries prior state (``previous_snapshot``), the current wall-clock
    ``timestamp`` + ``asset`` (both needed by the Session analyzer for phase
    resolution and expiry checks), and a free-form ``values`` bag so later
    layers can read earlier ones without re-hitting the store.

    Fields are optional to keep test construction terse; analyzers that require
    a field must handle the ``None`` case by emitting a warning and degrading —
    never by raising.
    """

    previous_snapshot: MarketSnapshot | None = None
    timestamp: datetime | None = None
    asset: AssetProfile | None = None
    values: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LayerResult:
    """Uniform return type for every analyzer / classifier / scorer.

    ``value`` carries the layer's primary output (an enum, a score, a dict,
    etc.). ``reasons`` are human-readable strings explaining the decision;
    ``warnings`` flag degradations (short series, NaN, missing keys) that did
    not prevent a result but should be surfaced to the user.

    ``features_read`` and ``contributions`` are the M1 additive trace fields
    (spec §12.2). Both are optional (default empty) so pre-M1 callers keep
    working; analyzers that participate in tracing populate them per call so
    downstream tooling can answer "which features drove this layer's output".
    ``features_read`` is a stable list of store keys the analyzer consulted
    on THIS call; ``contributions`` maps a symbolic per-layer name to a
    signed score contribution.
    """

    value: Any
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    features_read: list[str] = field(default_factory=list)
    contributions: dict[str, float] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Layer 1 – Context
# ---------------------------------------------------------------------------


@runtime_checkable
class ContextAnalyzer(Protocol):
    def analyze(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult: ...  # value: MarketBias


# ---------------------------------------------------------------------------
# Layer 1.5 – Session (only analyzer that writes to the store)
# ---------------------------------------------------------------------------


@runtime_checkable
class SessionAnalyzer(Protocol):
    def analyze(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult: ...  # value: SessionPhase; also writes session.* to store


# ---------------------------------------------------------------------------
# Layer 2 – Trend
# ---------------------------------------------------------------------------


@runtime_checkable
class TrendAnalyzer(Protocol):
    def analyze(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult: ...  # value: TrendStrength


# ---------------------------------------------------------------------------
# Layer 3 – Volatility
# ---------------------------------------------------------------------------


@runtime_checkable
class VolatilityAnalyzer(Protocol):
    def analyze(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult: ...  # value: Volatility


# ---------------------------------------------------------------------------
# Layer 4 – Structure
# ---------------------------------------------------------------------------


@runtime_checkable
class StructureAnalyzer(Protocol):
    def analyze(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult: ...  # value: MarketStructure


# ---------------------------------------------------------------------------
# Layer 5 / 5b – Regime & Transition
# ---------------------------------------------------------------------------


@runtime_checkable
class RegimeClassifier(Protocol):
    def classify(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult: ...  # value: MarketRegime


@runtime_checkable
class TransitionDetector(Protocol):
    def detect(
        self,
        current: MarketRegime,
        previous: MarketRegime | None,
        config: MIEConfig,
    ) -> LayerResult: ...  # value: RegimeTransition


# ---------------------------------------------------------------------------
# Layer 6a / 6b – Scoring
# ---------------------------------------------------------------------------


@runtime_checkable
class ConfidenceScorer(Protocol):
    def score(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult: ...  # value: int in [0, 100]


@runtime_checkable
class QualityScorer(Protocol):
    def score(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult: ...  # value: int in [0, 100]


# ---------------------------------------------------------------------------
# Layer 7 / 8 – Recommendation
# ---------------------------------------------------------------------------


@runtime_checkable
class StrategyRecommender(Protocol):
    def recommend(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult: ...  # value: list[StrategyScore]


@runtime_checkable
class RiskRecommender(Protocol):
    def recommend(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult: ...  # value: RiskRecommendation


__all__ = [
    "AnalyzerContext",
    "LayerResult",
    "ContextAnalyzer",
    "SessionAnalyzer",
    "TrendAnalyzer",
    "VolatilityAnalyzer",
    "StructureAnalyzer",
    "RegimeClassifier",
    "TransitionDetector",
    "ConfidenceScorer",
    "QualityScorer",
    "StrategyRecommender",
    "RiskRecommender",
    # re-export for convenience
    "MarketBias",
    "SessionPhase",
    "TrendStrength",
    "Volatility",
    "MarketStructure",
    "MarketRegime",
    "RegimeTransition",
]
