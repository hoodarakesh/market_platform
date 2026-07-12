"""``ReplayKnowledge`` assembly (§16) — the Learning Engine's future input
surface. Small, per-session, and config-driven (no ML, no hardcoded
thresholds — every classifier rule lives in ``KnowledgeConfig``).

``false_breakouts`` / ``exhaustion_signals`` / ``reversal_signals`` /
``news_event_candles`` need no threshold at all: MIE already has dedicated
``MarketRegime`` values for exhaustion (``TREND_EXHAUSTION``), reversal
(``REVERSAL``), and news events (``NEWS_EVENT``); a false breakout is simply
a ``BREAKOUT_UP``/``BREAKOUT_DOWN`` run that reverts straight back to
``RANGE`` instead of continuing into a trend.

An empty timeline (e.g. a holiday session) produces no knowledge —
``dominant_regime``/``dominant_session_phase`` are required fields with no
sensible value for zero candles, so the caller (``engine/session.py`` in
continuous mode) skips those sessions rather than forcing a placeholder.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from mie.contracts import MarketRegime, SessionPhase, Volatility

from ..contracts import ReplayKnowledge, SessionClass

if TYPE_CHECKING:
    from datetime import date, time

    from mie.contracts import MarketSnapshot

    from ..config import KnowledgeConfig, SessionClassRule
    from ..contracts import ReplayTimeline

_TREND_REGIMES = frozenset({MarketRegime.TREND_UP, MarketRegime.TREND_DOWN})
_BREAKOUT_REGIMES = frozenset({MarketRegime.BREAKOUT_UP, MarketRegime.BREAKOUT_DOWN})


def build_knowledge(
    *,
    replay_id: str,
    session_id: str,
    instrument: str,
    session_date: date,
    timeline: ReplayTimeline,
    config: KnowledgeConfig,
) -> ReplayKnowledge | None:
    snapshots = timeline.snapshots
    total = len(snapshots)
    if total == 0:
        return None

    regime_counts: Counter[MarketRegime] = Counter(s.market_regime for s in snapshots)
    dominant_regime = regime_counts.most_common(1)[0][0]
    regime_shares = {regime: count / total for regime, count in regime_counts.items()}

    phase_counts: Counter[SessionPhase] = Counter(s.session_phase for s in snapshots)
    dominant_session_phase = phase_counts.most_common(1)[0][0]

    volatility_counts: Counter[Volatility] = Counter(s.volatility for s in snapshots)
    volatility_profile = {vol: count / total for vol, count in volatility_counts.items()}

    trend_snapshots = [s for s in snapshots if s.market_regime in _TREND_REGIMES]
    first_trend_detected = trend_snapshots[0].timestamp.time() if trend_snapshots else None

    largest_confidence_drop, largest_confidence_drop_at = _largest_confidence_drop(snapshots)

    news_event_candles = regime_counts.get(MarketRegime.NEWS_EVENT, 0)

    session_class, market_summary = _classify(
        config,
        dominant_regime=dominant_regime,
        regime_shares=regime_shares,
        volatility_profile=volatility_profile,
        news_event_candles=news_event_candles,
    )

    return ReplayKnowledge(
        replay_id=replay_id,
        session_id=session_id,
        instrument=instrument,
        session_date=session_date,
        market_summary=market_summary,
        dominant_regime=dominant_regime,
        regime_shares=regime_shares,
        regime_changes=len(timeline.regime_changes()),
        first_trend_detected=first_trend_detected,
        trend_duration_minutes=len(trend_snapshots),
        confidence_peak=max(s.confidence for s in snapshots),
        confidence_trough=min(s.confidence for s in snapshots),
        largest_confidence_drop=largest_confidence_drop,
        largest_confidence_drop_at=largest_confidence_drop_at,
        average_market_quality=round(sum(s.market_quality for s in snapshots) / total),
        false_breakouts=_count_false_breakouts(snapshots),
        exhaustion_signals=regime_counts.get(MarketRegime.TREND_EXHAUSTION, 0),
        reversal_signals=regime_counts.get(MarketRegime.REVERSAL, 0),
        news_event_candles=news_event_candles,
        volatility_profile=volatility_profile,
        dominant_session_phase=dominant_session_phase,
        trade_allowed_share=sum(1 for s in snapshots if s.trade_allowed) / total,
        session_class=SessionClass(session_class),
    )


def _largest_confidence_drop(
    snapshots: list[MarketSnapshot],
) -> tuple[int, time | None]:
    largest = 0
    largest_at: time | None = None
    for prev, curr in zip(snapshots, snapshots[1:], strict=False):
        drop = prev.confidence - curr.confidence
        if drop > largest:
            largest = drop
            largest_at = curr.timestamp.time()
    return largest, largest_at


def _count_false_breakouts(snapshots: list[MarketSnapshot]) -> int:
    """A breakout run (``BREAKOUT_UP``/``BREAKOUT_DOWN``) that reverts
    straight back to ``RANGE`` instead of continuing into a trend."""
    count = 0
    in_breakout = False
    for s in snapshots:
        is_breakout = s.market_regime in _BREAKOUT_REGIMES
        if in_breakout and not is_breakout and s.market_regime is MarketRegime.RANGE:
            count += 1
        in_breakout = is_breakout
    return count


def _classify(
    config: KnowledgeConfig,
    *,
    dominant_regime: MarketRegime,
    regime_shares: dict[MarketRegime, float],
    volatility_profile: dict[Volatility, float],
    news_event_candles: int,
) -> tuple[str, str]:
    for rule in config.session_classes:
        if _rule_matches(
            rule,
            dominant_regime=dominant_regime,
            regime_shares=regime_shares,
            volatility_profile=volatility_profile,
            news_event_candles=news_event_candles,
        ):
            return rule.session_class, rule.market_summary
    return config.default_session_class, config.default_market_summary


def _rule_matches(
    rule: SessionClassRule,
    *,
    dominant_regime: MarketRegime,
    regime_shares: dict[MarketRegime, float],
    volatility_profile: dict[Volatility, float],
    news_event_candles: int,
) -> bool:
    if rule.dominant_regime is not None:
        if dominant_regime.value != rule.dominant_regime:
            return False
        if (
            rule.min_regime_share is not None
            and regime_shares.get(dominant_regime, 0.0) < rule.min_regime_share
        ):
            return False
    if rule.volatility_levels:
        share = sum(
            volatility_profile.get(Volatility(level), 0.0) for level in rule.volatility_levels
        )
        if rule.min_volatility_share is not None and share < rule.min_volatility_share:
            return False
    return not (
        rule.min_news_event_candles is not None
        and news_event_candles < rule.min_news_event_candles
    )


__all__ = ["build_knowledge"]
