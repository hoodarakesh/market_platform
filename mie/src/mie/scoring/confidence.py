"""Layer 6a — Confidence scorer.

Aggregates per-component subscores using the weights in
``config.confidence.weights``. Weight keys map to upstream layer outputs:
``context`` → bias, ``trend``, ``volatility``, ``structure``, ``regime``,
``session``. Missing weight keys are treated as 0 (config-driven — a shop that
doesn't care about a component can just omit it, provided the remainder still
sums to 1.0 per ``_WeightMap``).

Per-enum subscore tables live at module scope. They're structural, not
tunable thresholds: shifting the *aggregate* score is the job of the weights.
The M2 grep test intentionally exempts this module for that reason.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..analyzers.base import AnalyzerContext, LayerResult
from ..contracts import (
    MarketBias,
    MarketRegime,
    MarketStructure,
    SessionPhase,
    TrendStrength,
    Volatility,
)
from ..regime.rules_classifier import (
    CTX_BIAS,
    CTX_REGIME,
    CTX_SESSION_PHASE,
    CTX_STRUCTURE,
    CTX_TREND,
    CTX_VOLATILITY,
)

if TYPE_CHECKING:
    from ..config import MIEConfig
    from ..feature_store.protocol import MarketFeatureStore


_BIAS_SCORE: dict[MarketBias, float] = {
    MarketBias.BULLISH: 100.0,
    MarketBias.BEARISH: 100.0,
    MarketBias.NEUTRAL: 30.0,
}

_TREND_SCORE: dict[TrendStrength, float] = {
    TrendStrength.STRONG: 100.0,
    TrendStrength.WEAK: 50.0,
    TrendStrength.SIDEWAYS: 20.0,
}

_VOLATILITY_SCORE: dict[Volatility, float] = {
    Volatility.NORMAL: 100.0,
    Volatility.LOW: 60.0,
    Volatility.HIGH: 60.0,
    Volatility.EXPLOSIVE: 30.0,
}

_STRUCTURE_SCORE: dict[MarketStructure, float] = {
    MarketStructure.HH_HL: 100.0,
    MarketStructure.LH_LL: 100.0,
    MarketStructure.EXPANSION: 80.0,
    MarketStructure.COMPRESSION: 60.0,
    MarketStructure.ACCUMULATION: 70.0,
    MarketStructure.DISTRIBUTION: 60.0,
    MarketStructure.PULLBACK: 70.0,
    MarketStructure.MIXED: 30.0,
}

_REGIME_SCORE: dict[MarketRegime, float] = {
    MarketRegime.TREND_UP: 100.0,
    MarketRegime.TREND_DOWN: 100.0,
    MarketRegime.BREAKOUT_UP: 90.0,
    MarketRegime.BREAKOUT_DOWN: 90.0,
    MarketRegime.RANGE: 70.0,
    MarketRegime.ACCUMULATION: 60.0,
    MarketRegime.TREND_EXHAUSTION: 50.0,
    MarketRegime.REVERSAL: 50.0,
    MarketRegime.NEWS_EVENT: 20.0,
    MarketRegime.NO_TRADE: 0.0,
    MarketRegime.UNKNOWN: 0.0,
}

_SESSION_SCORE: dict[SessionPhase, float] = {
    SessionPhase.TREND_HOURS: 100.0,
    SessionPhase.POWER_HOUR: 95.0,
    SessionPhase.DISCOVERY: 80.0,
    SessionPhase.OPENING: 70.0,
    SessionPhase.MIDDAY: 60.0,
    SessionPhase.CLOSING: 50.0,
    SessionPhase.EXPIRY: 40.0,
    SessionPhase.EVENT: 20.0,
    SessionPhase.PRE_OPEN: 0.0,
    SessionPhase.POST_CLOSE: 0.0,
}

# Weight-key → (ctx.values key, subscore table). Adding a new component here
# is the only code change ever needed to grow the score model.
_COMPONENTS: dict[str, tuple[str, dict]] = {
    "context": (CTX_BIAS, _BIAS_SCORE),
    "trend": (CTX_TREND, _TREND_SCORE),
    "volatility": (CTX_VOLATILITY, _VOLATILITY_SCORE),
    "structure": (CTX_STRUCTURE, _STRUCTURE_SCORE),
    "regime": (CTX_REGIME, _REGIME_SCORE),
    "session": (CTX_SESSION_PHASE, _SESSION_SCORE),
}


class RuleConfidenceScorer:
    """Weighted-average confidence over Layers 1–5 outputs."""

    def score(
        self,
        store: MarketFeatureStore,  # noqa: ARG002 - confidence is state-only in v1
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult:
        reasons: list[str] = []
        warnings: list[str] = []
        # Confidence composes ctx.values only — no store reads.
        contributions: dict[str, float] = {}

        weights = config.confidence.weights
        total = 0.0
        for weight_key, weight in weights.items():
            if weight_key not in _COMPONENTS:
                warnings.append(
                    f"confidence weight {weight_key!r} has no subscore table; contributing 0"
                )
                continue
            ctx_key, table = _COMPONENTS[weight_key]
            value = ctx.values.get(ctx_key)
            if value is None:
                warnings.append(f"missing {ctx_key!r} for confidence.{weight_key}; contributing 0")
                subscore = 0.0
            else:
                subscore = table.get(value, 0.0)
            contribution = weight * subscore
            total += contribution
            contributions[weight_key] = contribution
            reasons.append(
                f"confidence.{weight_key} = {subscore:.0f} × {weight:.2f} = {contribution:.1f}"
            )

        final = _clamp_to_int(total)
        reasons.append(f"confidence = {final}/100")
        return LayerResult(
            value=final,
            reasons=reasons,
            warnings=warnings,
            features_read=[],
            contributions=contributions,
        )


def _clamp_to_int(value: float) -> int:
    return max(0, min(100, int(round(value))))


__all__ = ["RuleConfidenceScorer"]
