"""M5 acceptance: ``build_summary`` aggregates a hand-built timeline correctly."""

from __future__ import annotations

from datetime import datetime, timezone

from mie.contracts import MarketRegime, RegimeTransition, StrategyScore

from mre.contracts import ReplayTimeline
from mre.report.summary import build_summary


def test_empty_timeline_produces_zeroed_summary() -> None:
    timeline = ReplayTimeline(session_id="s", instrument="fixture")
    summary = build_summary(timeline)
    assert summary.total_candles == 0
    assert summary.avg_confidence == 0.0
    assert summary.top_recommended_strategy is None


def test_regime_bucket_counts(make_snapshot) -> None:
    snapshots = [
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc), market_regime=MarketRegime.TREND_UP),
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc), market_regime=MarketRegime.TREND_UP),
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 2, tzinfo=timezone.utc), market_regime=MarketRegime.TREND_DOWN),
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 3, tzinfo=timezone.utc), market_regime=MarketRegime.RANGE),
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 4, tzinfo=timezone.utc), market_regime=MarketRegime.ACCUMULATION),
    ]
    timeline = ReplayTimeline(session_id="s", instrument="fixture", snapshots=snapshots)
    summary = build_summary(timeline)

    assert summary.total_candles == 5
    assert summary.trend_up_candles == 2
    assert summary.trend_down_candles == 1
    assert summary.range_candles == 1
    assert summary.other_candles == 1  # ACCUMULATION falls into "other"
    assert summary.session_date == snapshots[0].timestamp.date()


def test_confidence_and_quality_stats(make_snapshot) -> None:
    snapshots = [
        make_snapshot(
            timestamp=datetime(2026, 1, 8, 10, i, tzinfo=timezone.utc),
            confidence=c,
            market_quality=q,
        )
        for i, (c, q) in enumerate([(40, 50), (80, 90), (60, 70)])
    ]
    timeline = ReplayTimeline(session_id="s", instrument="fixture", snapshots=snapshots)
    summary = build_summary(timeline)

    assert summary.avg_confidence == (40 + 80 + 60) / 3
    assert summary.max_confidence == 80
    assert summary.min_confidence == 40
    assert summary.avg_quality == (50 + 90 + 70) / 3


def test_trade_allowed_and_no_trade_percentages(make_snapshot) -> None:
    snapshots = [
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc), trade_allowed=True),
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc), trade_allowed=True),
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 2, tzinfo=timezone.utc), trade_allowed=False, market_regime=MarketRegime.NO_TRADE),
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 3, tzinfo=timezone.utc), trade_allowed=False, market_regime=MarketRegime.NO_TRADE),
    ]
    timeline = ReplayTimeline(session_id="s", instrument="fixture", snapshots=snapshots)
    summary = build_summary(timeline)

    assert summary.trade_allowed_pct == 50.0
    assert summary.no_trade_pct == 50.0


def test_regime_changes_and_transitions_detected(make_snapshot) -> None:
    snapshots = [
        make_snapshot(
            timestamp=datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc),
            market_regime=MarketRegime.RANGE,
        ),
        make_snapshot(
            timestamp=datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc),
            market_regime=MarketRegime.BREAKOUT_UP,
            regime_transition=RegimeTransition.RANGE_TO_BREAKOUT,
        ),
        make_snapshot(
            timestamp=datetime(2026, 1, 8, 10, 2, tzinfo=timezone.utc),
            market_regime=MarketRegime.TREND_UP,
            regime_transition=RegimeTransition.BREAKOUT_TO_TREND,
        ),
    ]
    timeline = ReplayTimeline(session_id="s", instrument="fixture", snapshots=snapshots)
    summary = build_summary(timeline)

    assert summary.regime_changes == 2
    assert summary.transitions_detected == 2


def test_top_recommended_strategy(make_snapshot) -> None:
    def score(name: str) -> StrategyScore:
        return StrategyScore(strategy=name, score=80, confidence=70, matched_rules=["r1"], missing_rules=[])

    snapshots = [
        make_snapshot(
            timestamp=datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc),
            recommended_strategies=[score("alpha"), score("beta")],
        ),
        make_snapshot(
            timestamp=datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc),
            recommended_strategies=[score("alpha")],
        ),
        make_snapshot(
            timestamp=datetime(2026, 1, 8, 10, 2, tzinfo=timezone.utc),
            recommended_strategies=[score("beta")],
        ),
    ]
    timeline = ReplayTimeline(session_id="s", instrument="fixture", snapshots=snapshots)
    summary = build_summary(timeline)

    assert summary.top_recommended_strategy == "alpha"
    assert summary.top_strategy_share_pct == (2 / 3) * 100.0
