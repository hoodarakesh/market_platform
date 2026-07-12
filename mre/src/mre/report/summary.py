"""``ReplaySummary`` aggregation (§13.1) — business observations over a
completed (or in-progress) ``ReplayTimeline``.

Pure function of the timeline's snapshots; no side effects, no store access,
no wall clock. An empty timeline produces an all-zeros summary rather than
raising — a session that never processed a candle is a valid (if
uninteresting) state, not an error.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from mie.contracts import MarketRegime, RegimeTransition

from ..contracts import ReplaySummary

if TYPE_CHECKING:
    from ..contracts import ReplayTimeline


def build_summary(timeline: ReplayTimeline) -> ReplaySummary:
    snapshots = timeline.snapshots
    total = len(snapshots)
    if total == 0:
        return ReplaySummary(instrument=timeline.instrument)

    trend_up = sum(1 for s in snapshots if s.market_regime is MarketRegime.TREND_UP)
    trend_down = sum(1 for s in snapshots if s.market_regime is MarketRegime.TREND_DOWN)
    range_count = sum(1 for s in snapshots if s.market_regime is MarketRegime.RANGE)
    other = total - trend_up - trend_down - range_count

    confidences = [s.confidence for s in snapshots]
    qualities = [s.market_quality for s in snapshots]
    trade_allowed_count = sum(1 for s in snapshots if s.trade_allowed)
    transitions_detected = sum(
        1 for s in snapshots if s.regime_transition is not RegimeTransition.NONE
    )

    strategy_counts: Counter[str] = Counter()
    for s in snapshots:
        for scored in s.recommended_strategies:
            strategy_counts[scored.strategy] += 1
    top_strategy, top_count = (
        strategy_counts.most_common(1)[0] if strategy_counts else (None, 0)
    )

    return ReplaySummary(
        session_date=snapshots[0].timestamp.date(),
        instrument=timeline.instrument,
        total_candles=total,
        trend_up_candles=trend_up,
        trend_down_candles=trend_down,
        range_candles=range_count,
        other_candles=other,
        regime_changes=len(timeline.regime_changes()),
        transitions_detected=transitions_detected,
        avg_confidence=sum(confidences) / total,
        max_confidence=max(confidences),
        min_confidence=min(confidences),
        avg_quality=sum(qualities) / total,
        trade_allowed_pct=trade_allowed_count / total * 100.0,
        no_trade_pct=(total - trade_allowed_count) / total * 100.0,
        top_recommended_strategy=top_strategy,
        top_strategy_share_pct=(top_count / total * 100.0) if top_strategy else 0.0,
    )


__all__ = ["build_summary"]
