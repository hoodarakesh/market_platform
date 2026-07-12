"""M7 acceptance: ``ReplayKnowledge`` assembly from hand-constructed
timelines, and the config-driven ``session_class``/``market_summary``
classifier."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from mie.contracts import MarketRegime, SessionPhase, Volatility
from pydantic import ValidationError

from mre.config import KnowledgeConfig, SessionClassRule
from mre.contracts import ReplayTimeline, SessionClass
from mre.report.knowledge import build_knowledge


def _ts(i: int) -> datetime:
    return datetime(2026, 1, 8, 9, 15, tzinfo=timezone.utc).replace(minute=15 + i)


def _timeline(snapshots) -> ReplayTimeline:
    return ReplayTimeline(session_id="s", instrument="fixture-symbol", snapshots=snapshots)


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def test_empty_timeline_produces_no_knowledge() -> None:
    result = build_knowledge(
        replay_id="r",
        session_id="s",
        instrument="fixture-symbol",
        session_date=_ts(0).date(),
        timeline=_timeline([]),
        config=KnowledgeConfig(),
    )
    assert result is None


def test_dominant_regime_and_shares(make_snapshot) -> None:
    snapshots = [
        make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.TREND_UP),
        make_snapshot(timestamp=_ts(1), market_regime=MarketRegime.TREND_UP),
        make_snapshot(timestamp=_ts(2), market_regime=MarketRegime.RANGE),
    ]
    k = build_knowledge(
        replay_id="r",
        session_id="s",
        instrument="fixture-symbol",
        session_date=_ts(0).date(),
        timeline=_timeline(snapshots),
        config=KnowledgeConfig(),
    )
    assert k is not None
    assert k.dominant_regime is MarketRegime.TREND_UP
    assert k.regime_shares[MarketRegime.TREND_UP] == pytest.approx(2 / 3)
    assert k.regime_shares[MarketRegime.RANGE] == pytest.approx(1 / 3)
    assert k.trend_duration_minutes == 2
    assert k.first_trend_detected == _ts(0).time()


def test_exhaustion_reversal_news_event_counts(make_snapshot) -> None:
    snapshots = [
        make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.TREND_UP),
        make_snapshot(timestamp=_ts(1), market_regime=MarketRegime.TREND_EXHAUSTION),
        make_snapshot(timestamp=_ts(2), market_regime=MarketRegime.REVERSAL),
        make_snapshot(timestamp=_ts(3), market_regime=MarketRegime.NEWS_EVENT),
        make_snapshot(timestamp=_ts(4), market_regime=MarketRegime.NEWS_EVENT),
    ]
    k = build_knowledge(
        replay_id="r",
        session_id="s",
        instrument="fixture-symbol",
        session_date=_ts(0).date(),
        timeline=_timeline(snapshots),
        config=KnowledgeConfig(),
    )
    assert k is not None
    assert k.exhaustion_signals == 1
    assert k.reversal_signals == 1
    assert k.news_event_candles == 2


def test_false_breakout_reverting_to_range_is_counted(make_snapshot) -> None:
    snapshots = [
        make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.RANGE),
        make_snapshot(timestamp=_ts(1), market_regime=MarketRegime.BREAKOUT_UP),
        make_snapshot(timestamp=_ts(2), market_regime=MarketRegime.BREAKOUT_UP),
        make_snapshot(timestamp=_ts(3), market_regime=MarketRegime.RANGE),
        make_snapshot(timestamp=_ts(4), market_regime=MarketRegime.BREAKOUT_DOWN),
        make_snapshot(timestamp=_ts(5), market_regime=MarketRegime.TREND_DOWN),  # real breakout
    ]
    k = build_knowledge(
        replay_id="r",
        session_id="s",
        instrument="fixture-symbol",
        session_date=_ts(0).date(),
        timeline=_timeline(snapshots),
        config=KnowledgeConfig(),
    )
    assert k is not None
    assert k.false_breakouts == 1


def test_largest_confidence_drop(make_snapshot) -> None:
    snapshots = [
        make_snapshot(timestamp=_ts(0), confidence=80),
        make_snapshot(timestamp=_ts(1), confidence=75),
        make_snapshot(timestamp=_ts(2), confidence=40),
        make_snapshot(timestamp=_ts(3), confidence=60),
    ]
    k = build_knowledge(
        replay_id="r",
        session_id="s",
        instrument="fixture-symbol",
        session_date=_ts(0).date(),
        timeline=_timeline(snapshots),
        config=KnowledgeConfig(),
    )
    assert k is not None
    assert k.largest_confidence_drop == 35
    assert k.largest_confidence_drop_at == _ts(2).time()
    assert k.confidence_peak == 80
    assert k.confidence_trough == 40


def test_dominant_session_phase_and_trade_allowed_share(make_snapshot) -> None:
    snapshots = [
        make_snapshot(timestamp=_ts(0), session_phase=SessionPhase.MIDDAY, trade_allowed=True),
        make_snapshot(timestamp=_ts(1), session_phase=SessionPhase.MIDDAY, trade_allowed=False),
        make_snapshot(timestamp=_ts(2), session_phase=SessionPhase.CLOSING, trade_allowed=True),
    ]
    k = build_knowledge(
        replay_id="r",
        session_id="s",
        instrument="fixture-symbol",
        session_date=_ts(0).date(),
        timeline=_timeline(snapshots),
        config=KnowledgeConfig(),
    )
    assert k is not None
    assert k.dominant_session_phase is SessionPhase.MIDDAY
    assert k.trade_allowed_share == pytest.approx(2 / 3)


# ---------------------------------------------------------------------------
# Classifier
# ---------------------------------------------------------------------------


def test_classify_first_matching_rule_wins(make_snapshot) -> None:
    config = KnowledgeConfig(
        session_classes=[
            SessionClassRule(
                session_class="EVENT_DAY",
                market_summary="News event day",
                min_news_event_candles=1,
            ),
            SessionClassRule(
                session_class="TREND_UP_DAY",
                market_summary="Strong trend up day",
                dominant_regime="TREND_UP",
                min_regime_share=0.5,
            ),
        ]
    )
    snapshots = [
        make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.TREND_UP),
        make_snapshot(timestamp=_ts(1), market_regime=MarketRegime.TREND_UP),
        make_snapshot(timestamp=_ts(2), market_regime=MarketRegime.NEWS_EVENT),
    ]
    k = build_knowledge(
        replay_id="r",
        session_id="s",
        instrument="fixture-symbol",
        session_date=_ts(0).date(),
        timeline=_timeline(snapshots),
        config=config,
    )
    assert k is not None
    # EVENT_DAY listed first and its condition holds -> wins even though
    # TREND_UP_DAY's condition also holds.
    assert k.session_class is SessionClass.EVENT_DAY
    assert k.market_summary == "News event day"


def test_classify_falls_back_to_default_when_nothing_matches(make_snapshot) -> None:
    config = KnowledgeConfig(
        session_classes=[
            SessionClassRule(
                session_class="TREND_UP_DAY",
                market_summary="Strong trend up day",
                dominant_regime="TREND_UP",
                min_regime_share=0.9,
            ),
        ],
        default_session_class="MIXED_DAY",
        default_market_summary="Mixed / indeterminate day",
    )
    snapshots = [
        make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.TREND_UP),
        make_snapshot(timestamp=_ts(1), market_regime=MarketRegime.RANGE),
    ]
    k = build_knowledge(
        replay_id="r",
        session_id="s",
        instrument="fixture-symbol",
        session_date=_ts(0).date(),
        timeline=_timeline(snapshots),
        config=config,
    )
    assert k is not None
    assert k.session_class is SessionClass.MIXED_DAY
    assert k.market_summary == "Mixed / indeterminate day"


def test_classify_volatility_rule(make_snapshot) -> None:
    config = KnowledgeConfig(
        session_classes=[
            SessionClassRule(
                session_class="VOLATILE_DAY",
                market_summary="Volatile / explosive day",
                volatility_levels=["HIGH", "EXPLOSIVE"],
                min_volatility_share=0.5,
            ),
        ]
    )
    snapshots = [
        make_snapshot(timestamp=_ts(0), volatility=Volatility.HIGH),
        make_snapshot(timestamp=_ts(1), volatility=Volatility.EXPLOSIVE),
        make_snapshot(timestamp=_ts(2), volatility=Volatility.NORMAL),
    ]
    k = build_knowledge(
        replay_id="r",
        session_id="s",
        instrument="fixture-symbol",
        session_date=_ts(0).date(),
        timeline=_timeline(snapshots),
        config=config,
    )
    assert k is not None
    assert k.session_class is SessionClass.VOLATILE_DAY


def test_default_config_classifies_a_strong_trend_session(make_snapshot, default_config_path) -> None:
    from mre.config import load_config

    knowledge_config = load_config(default_config_path).knowledge
    snapshots = [
        make_snapshot(timestamp=_ts(i), market_regime=MarketRegime.TREND_UP) for i in range(8)
    ]
    k = build_knowledge(
        replay_id="r",
        session_id="s",
        instrument="fixture-symbol",
        session_date=_ts(0).date(),
        timeline=_timeline(snapshots),
        config=knowledge_config,
    )
    assert k is not None
    assert k.session_class is SessionClass.TREND_UP_DAY


# ---------------------------------------------------------------------------
# Config validation
# ---------------------------------------------------------------------------


def test_session_class_rule_rejects_unknown_session_class() -> None:
    with pytest.raises(ValidationError):
        SessionClassRule(
            session_class="NOT_A_REAL_CLASS", market_summary="x", dominant_regime="TREND_UP"
        )


def test_session_class_rule_rejects_unknown_dominant_regime() -> None:
    with pytest.raises(ValidationError):
        SessionClassRule(
            session_class="TREND_UP_DAY", market_summary="x", dominant_regime="NOT_A_REGIME"
        )


def test_session_class_rule_rejects_unknown_volatility_level() -> None:
    with pytest.raises(ValidationError):
        SessionClassRule(
            session_class="VOLATILE_DAY", market_summary="x", volatility_levels=["MEGA"]
        )


def test_session_class_rule_requires_at_least_one_condition() -> None:
    with pytest.raises(ValidationError):
        SessionClassRule(session_class="MIXED_DAY", market_summary="x")
