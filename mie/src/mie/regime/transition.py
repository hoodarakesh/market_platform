"""Layer 5b — Regime transition detector.

Pure mapping from (previous, current) regime pair → ``RegimeTransition``.
No store reads, no config numeric thresholds.

Contract:

- ``previous is None`` → ``RegimeTransition.NONE`` (first snapshot of a
  session; no prior state to transition from).
- Either regime is ``UNKNOWN`` → ``RegimeTransition.UNKNOWN``.
- ``previous == current`` and equals ``RANGE`` → ``RANGE_TO_RANGE`` (spec
  distinguishes range-persist from other same-regime cases).
- ``previous == current`` for any other regime → ``NONE`` (no transition).
- Otherwise, look up the pair in the transition table; unmapped pairs → ``NONE``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..analyzers.base import LayerResult
from ..contracts import MarketRegime, RegimeTransition

if TYPE_CHECKING:
    from ..config import MIEConfig


# (previous, current) → RegimeTransition. Only meaningful transitions live
# here; anything else falls through to NONE.
_TRANSITION_TABLE: dict[tuple[MarketRegime, MarketRegime], RegimeTransition] = {
    # Range → Breakout
    (MarketRegime.RANGE, MarketRegime.BREAKOUT_UP): RegimeTransition.RANGE_TO_BREAKOUT,
    (MarketRegime.RANGE, MarketRegime.BREAKOUT_DOWN): RegimeTransition.RANGE_TO_BREAKOUT,
    # Breakout → Trend
    (MarketRegime.BREAKOUT_UP, MarketRegime.TREND_UP): RegimeTransition.BREAKOUT_TO_TREND,
    (MarketRegime.BREAKOUT_DOWN, MarketRegime.TREND_DOWN): RegimeTransition.BREAKOUT_TO_TREND,
    # Trend → Exhaustion
    (MarketRegime.TREND_UP, MarketRegime.TREND_EXHAUSTION): RegimeTransition.TREND_TO_EXHAUSTION,
    (MarketRegime.TREND_DOWN, MarketRegime.TREND_EXHAUSTION): RegimeTransition.TREND_TO_EXHAUSTION,
    # Trend → Reversal (either explicit REVERSAL or flip to the opposite trend)
    (MarketRegime.TREND_UP, MarketRegime.REVERSAL): RegimeTransition.TREND_TO_REVERSAL,
    (MarketRegime.TREND_DOWN, MarketRegime.REVERSAL): RegimeTransition.TREND_TO_REVERSAL,
    (MarketRegime.TREND_UP, MarketRegime.TREND_DOWN): RegimeTransition.TREND_TO_REVERSAL,
    (MarketRegime.TREND_DOWN, MarketRegime.TREND_UP): RegimeTransition.TREND_TO_REVERSAL,
    # Reversal → new Trend
    (MarketRegime.REVERSAL, MarketRegime.TREND_UP): RegimeTransition.REVERSAL_TO_TREND,
    (MarketRegime.REVERSAL, MarketRegime.TREND_DOWN): RegimeTransition.REVERSAL_TO_TREND,
    # Trend → Range (loss of directional strength)
    (MarketRegime.TREND_UP, MarketRegime.RANGE): RegimeTransition.TREND_TO_RANGE,
    (MarketRegime.TREND_DOWN, MarketRegime.RANGE): RegimeTransition.TREND_TO_RANGE,
    # Range persistence
    (MarketRegime.RANGE, MarketRegime.RANGE): RegimeTransition.RANGE_TO_RANGE,
}


class RuleTransitionDetector:
    """Table lookup — ``(previous, current) → RegimeTransition``."""

    def detect(
        self,
        current: MarketRegime,
        previous: MarketRegime | None,
        config: MIEConfig,  # noqa: ARG002 - unused; kept for Protocol conformance
    ) -> LayerResult:
        reasons: list[str] = []
        # Transition detection is a pure (previous, current) table lookup —
        # no store reads, no numeric contributions.
        features_read: list[str] = []

        if previous is None:
            reasons.append("no previous_snapshot — RegimeTransition.NONE")
            return LayerResult(
                value=RegimeTransition.NONE,
                reasons=reasons,
                features_read=features_read,
            )

        if MarketRegime.UNKNOWN in (current, previous):
            reasons.append(
                f"UNKNOWN involved (prev={previous.value}, curr={current.value}) — UNKNOWN"
            )
            return LayerResult(
                value=RegimeTransition.UNKNOWN,
                reasons=reasons,
                features_read=features_read,
            )

        transition = _TRANSITION_TABLE.get((previous, current), RegimeTransition.NONE)
        reasons.append(f"{previous.value} → {current.value} = {transition.value}")
        return LayerResult(
            value=transition,
            reasons=reasons,
            features_read=features_read,
        )


__all__ = ["RuleTransitionDetector"]
