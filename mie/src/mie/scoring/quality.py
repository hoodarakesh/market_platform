"""Layer 6b — Market Quality scorer.

"Is today worth trading at all?" — orthogonal to confidence. High confidence
in a low-quality environment (e.g. EXPLOSIVE vol) should still yield
``trade_allowed=False``; the ``derive.is_trade_allowed`` helper wires both
gates.

Aggregates per-component subscores using the weights in ``config.quality.weights``.
Component keys: ``volatility``, ``trend``, ``structure``, ``session``, ``breadth``.
``breadth`` is the sole component that reads the store (``external.breadth``,
expected in ``[0, 1]``; falls back to ``0.5`` when absent).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..analyzers.base import AnalyzerContext, LayerResult
from ..contracts import MarketStructure, SessionPhase, TrendStrength, Volatility
from ..regime.rules_classifier import (
    CTX_SESSION_PHASE,
    CTX_STRUCTURE,
    CTX_TREND,
    CTX_VOLATILITY,
)

if TYPE_CHECKING:
    from ..config import MIEConfig
    from ..feature_store.protocol import MarketFeatureStore


_VOLATILITY_QUALITY: dict[Volatility, float] = {
    Volatility.NORMAL: 100.0,
    Volatility.HIGH: 70.0,
    Volatility.LOW: 50.0,
    Volatility.EXPLOSIVE: 10.0,
}

_TREND_QUALITY: dict[TrendStrength, float] = {
    TrendStrength.STRONG: 100.0,
    TrendStrength.WEAK: 60.0,
    TrendStrength.SIDEWAYS: 30.0,
}

_STRUCTURE_QUALITY: dict[MarketStructure, float] = {
    MarketStructure.HH_HL: 100.0,
    MarketStructure.LH_LL: 100.0,
    MarketStructure.EXPANSION: 90.0,
    MarketStructure.COMPRESSION: 60.0,
    MarketStructure.ACCUMULATION: 70.0,
    MarketStructure.DISTRIBUTION: 60.0,
    MarketStructure.PULLBACK: 70.0,
    MarketStructure.MIXED: 40.0,
}

_SESSION_QUALITY: dict[SessionPhase, float] = {
    SessionPhase.TREND_HOURS: 100.0,
    SessionPhase.POWER_HOUR: 90.0,
    SessionPhase.DISCOVERY: 80.0,
    SessionPhase.OPENING: 70.0,
    SessionPhase.MIDDAY: 60.0,
    SessionPhase.CLOSING: 50.0,
    SessionPhase.EXPIRY: 40.0,
    SessionPhase.EVENT: 20.0,
    SessionPhase.PRE_OPEN: 0.0,
    SessionPhase.POST_CLOSE: 0.0,
}

_BREADTH_DEFAULT = 0.5  # midpoint fallback when external.breadth is absent


# Subscore providers keyed by weight name. ``breadth`` uses the store; the
# others read from ctx.values.
_CTX_COMPONENTS: dict[str, tuple[str, dict]] = {
    "volatility": (CTX_VOLATILITY, _VOLATILITY_QUALITY),
    "trend": (CTX_TREND, _TREND_QUALITY),
    "structure": (CTX_STRUCTURE, _STRUCTURE_QUALITY),
    "session": (CTX_SESSION_PHASE, _SESSION_QUALITY),
}


class RuleQualityScorer:
    """Weighted-average market-quality score in ``[0, 100]``."""

    def score(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult:
        reasons: list[str] = []
        warnings: list[str] = []
        contributions: dict[str, float] = {}
        # ``external.breadth`` is the sole store read, and only when a
        # ``breadth`` weight is configured. Declaration follows the actual
        # code path so the drift test can compare against instrumented reads.
        features_read: list[str] = []

        weights = config.quality.weights
        total = 0.0
        for weight_key, weight in weights.items():
            if weight_key == "breadth":
                features_read.append("external.breadth")
                subscore = _breadth_subscore(store, warnings)
            elif weight_key in _CTX_COMPONENTS:
                ctx_key, table = _CTX_COMPONENTS[weight_key]
                value = ctx.values.get(ctx_key)
                if value is None:
                    warnings.append(f"missing {ctx_key!r} for quality.{weight_key}; contributing 0")
                    subscore = 0.0
                else:
                    subscore = table.get(value, 0.0)
            else:
                warnings.append(
                    f"quality weight {weight_key!r} has no subscore source; contributing 0"
                )
                continue
            contribution = weight * subscore
            total += contribution
            contributions[weight_key] = contribution
            reasons.append(
                f"quality.{weight_key} = {subscore:.0f} × {weight:.2f} = {contribution:.1f}"
            )

        final = _clamp_to_int(total)
        reasons.append(f"market_quality = {final}/100")
        return LayerResult(
            value=final,
            reasons=reasons,
            warnings=warnings,
            features_read=features_read,
            contributions=contributions,
        )


def _breadth_subscore(store: MarketFeatureStore, warnings: list[str]) -> float:
    raw = store.get("external.breadth") if store.exists("external.breadth") else None
    if raw is None:
        warnings.append(
            f"external.breadth missing; using midpoint {_BREADTH_DEFAULT} for quality.breadth"
        )
        raw = _BREADTH_DEFAULT
    val = float(raw)
    # Accept either [0, 1] fractional or [0, 100] percentage input.
    scaled = val * 100.0 if val <= 1.0 else val
    return max(0.0, min(100.0, scaled))


def _clamp_to_int(value: float) -> int:
    return max(0, min(100, int(round(value))))


__all__ = ["RuleQualityScorer"]
