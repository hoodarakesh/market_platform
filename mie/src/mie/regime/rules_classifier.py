"""Layer 5 — Rule-based regime classifier.

Reads the outputs of Layers 1–4 (bias, session phase, trend, volatility,
structure) via ``ctx.values``, plus one optional store key (``hourly.rsi``)
used to detect ``TREND_EXHAUSTION`` against ``config.regime.exhaustion_rsi``.

Ordering matters — earlier rules win. The intent is:

1. Degraded input → ``UNKNOWN``.
2. Market not open (or event window) → ``NO_TRADE`` / ``NEWS_EVENT``.
3. Prior trend + opposing bias signal → ``REVERSAL``.
4. Trend + confirming RSI / EXPLOSIVE volatility → ``TREND_EXHAUSTION``.
5. Structure calls out ``ACCUMULATION`` explicitly → ``ACCUMULATION``.
6. Strong directional trend → ``TREND_UP`` / ``TREND_DOWN``.
7. Structural expansion with directional bias → ``BREAKOUT_UP`` / ``_DOWN``.
8. Compression + sideways trend → ``RANGE``.
9. Fallback → ``RANGE`` (neutral, in-band).

Every ``MarketRegime`` value is reachable through at least one branch. The
grep test in M2 exempts this module, but the same discipline applies — no
threshold literal appears here; the sole scalar comparison uses
``config.regime.exhaustion_rsi``.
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

if TYPE_CHECKING:
    from ..config import MIEConfig
    from ..feature_store.protocol import MarketFeatureStore


# ``ctx.values`` keys the classifier consumes. Kept as constants so tests and
# the engine agree on names.
CTX_BIAS = "market_bias"
CTX_SESSION_PHASE = "session_phase"
CTX_TREND = "trend_strength"
CTX_VOLATILITY = "volatility"
CTX_STRUCTURE = "market_structure"
CTX_REGIME = "market_regime"  # written by this classifier for downstream scorers
CTX_CONFIDENCE = "confidence"  # written by ConfidenceScorer, read by strategy layer
CTX_QUALITY = "market_quality"  # written by QualityScorer, read by strategy layer
CTX_DIRECTION = "recommended_direction"  # derived pre-strategy; see engine (M6)
CTX_DEGRADED = "degraded"

_MARKET_CLOSED_PHASES = frozenset({SessionPhase.PRE_OPEN, SessionPhase.POST_CLOSE})


class RuleRegimeClassifier:
    """Rule-based regime classifier. Reaches every ``MarketRegime`` value."""

    def classify(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult:
        reasons: list[str] = []
        warnings: list[str] = []
        features_read: list[str] = []
        contributions: dict[str, float] = {}

        def _result(value: MarketRegime) -> LayerResult:
            return LayerResult(
                value=value,
                reasons=list(reasons),
                warnings=list(warnings),
                features_read=list(features_read),
                contributions=dict(contributions),
            )

        v = ctx.values
        if v.get(CTX_DEGRADED) is True:
            reasons.append("upstream validation flagged inputs as degraded — UNKNOWN")
            return _result(MarketRegime.UNKNOWN)

        bias: MarketBias | None = v.get(CTX_BIAS)
        phase: SessionPhase | None = v.get(CTX_SESSION_PHASE)
        trend: TrendStrength | None = v.get(CTX_TREND)
        volatility: Volatility | None = v.get(CTX_VOLATILITY)
        structure: MarketStructure | None = v.get(CTX_STRUCTURE)

        missing = [
            name
            for name, val in (
                (CTX_BIAS, bias),
                (CTX_SESSION_PHASE, phase),
                (CTX_TREND, trend),
                (CTX_VOLATILITY, volatility),
                (CTX_STRUCTURE, structure),
            )
            if val is None
        ]
        if missing:
            reasons.append(f"missing upstream context: {missing} — UNKNOWN")
            return _result(MarketRegime.UNKNOWN)

        # (2) Event / market-closed short-circuits.
        if phase is SessionPhase.EVENT:
            reasons.append("session phase = EVENT → NEWS_EVENT")
            return _result(MarketRegime.NEWS_EVENT)
        if phase in _MARKET_CLOSED_PHASES:
            reasons.append(f"session phase = {phase.value} → NO_TRADE")
            return _result(MarketRegime.NO_TRADE)

        # (3) Reversal — needs a prior snapshot showing a trend the opposite way.
        prev_regime = ctx.previous_snapshot.market_regime if ctx.previous_snapshot else None
        if prev_regime is MarketRegime.TREND_UP and bias is MarketBias.BEARISH:
            reasons.append("prior TREND_UP with fresh BEARISH bias → REVERSAL")
            return _result(MarketRegime.REVERSAL)
        if prev_regime is MarketRegime.TREND_DOWN and bias is MarketBias.BULLISH:
            reasons.append("prior TREND_DOWN with fresh BULLISH bias → REVERSAL")
            return _result(MarketRegime.REVERSAL)

        # (4) Trend exhaustion — RSI above config threshold, OR trend + EXPLOSIVE vol.
        # From here on we consult hourly.rsi, so declare it in features_read.
        features_read.append("hourly.rsi")
        rsi = store.get("hourly.rsi") if store.exists("hourly.rsi") else None
        rsi_val = float(rsi) if rsi is not None else None
        exhaustion_rsi = config.regime.exhaustion_rsi
        if rsi_val is not None:
            contributions["hourly_rsi"] = rsi_val

        in_trend = prev_regime in {MarketRegime.TREND_UP, MarketRegime.TREND_DOWN} or (
            trend is TrendStrength.STRONG
        )
        if in_trend and rsi_val is not None and rsi_val >= exhaustion_rsi:
            reasons.append(
                f"trend context + hourly.rsi {rsi_val:.1f} >= exhaustion_rsi "
                f"({exhaustion_rsi:.1f}) → TREND_EXHAUSTION"
            )
            return _result(MarketRegime.TREND_EXHAUSTION)
        if in_trend and volatility is Volatility.EXPLOSIVE:
            reasons.append("trend context + EXPLOSIVE volatility → TREND_EXHAUSTION")
            return _result(MarketRegime.TREND_EXHAUSTION)

        # (5) Explicit accumulation from the structure layer.
        if structure is MarketStructure.ACCUMULATION:
            reasons.append("structure = ACCUMULATION → ACCUMULATION")
            return _result(MarketRegime.ACCUMULATION)

        # (6) Strong trend + directional bias.
        if trend is TrendStrength.STRONG and bias is MarketBias.BULLISH:
            reasons.append("STRONG trend + BULLISH bias → TREND_UP")
            return _result(MarketRegime.TREND_UP)
        if trend is TrendStrength.STRONG and bias is MarketBias.BEARISH:
            reasons.append("STRONG trend + BEARISH bias → TREND_DOWN")
            return _result(MarketRegime.TREND_DOWN)

        # (7) Expansion structure + directional bias = breakout candidate.
        if structure is MarketStructure.EXPANSION and bias is MarketBias.BULLISH:
            reasons.append("EXPANSION structure + BULLISH bias → BREAKOUT_UP")
            return _result(MarketRegime.BREAKOUT_UP)
        if structure is MarketStructure.EXPANSION and bias is MarketBias.BEARISH:
            reasons.append("EXPANSION structure + BEARISH bias → BREAKOUT_DOWN")
            return _result(MarketRegime.BREAKOUT_DOWN)

        # (8) Compression / sideways → range.
        if structure is MarketStructure.COMPRESSION or trend is TrendStrength.SIDEWAYS:
            reasons.append(
                f"structure={structure.value}, trend={trend.value} → RANGE"
            )
            return _result(MarketRegime.RANGE)

        # (9) Fallback — no strong signal in either direction.
        reasons.append(
            f"no dominant signal (bias={bias.value}, trend={trend.value}, "
            f"structure={structure.value}) → RANGE"
        )
        return _result(MarketRegime.RANGE)


__all__ = [
    "RuleRegimeClassifier",
    "CTX_BIAS",
    "CTX_SESSION_PHASE",
    "CTX_TREND",
    "CTX_VOLATILITY",
    "CTX_STRUCTURE",
    "CTX_REGIME",
    "CTX_CONFIDENCE",
    "CTX_QUALITY",
    "CTX_DIRECTION",
    "CTX_DEGRADED",
]
