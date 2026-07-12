"""M0 acceptance: every §9 pydantic model round-trips through JSON."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from mie.contracts import (
    Direction,
    HoldingTime,
    MarketBias,
    MarketRegime,
    MarketSnapshot,
    MarketStructure,
    PositionSize,
    RegimeTransition,
    RiskRecommendation,
    SessionPhase,
    StopLossType,
    TargetType,
    TrendStrength,
    Volatility,
)
from pydantic import ValidationError

from mre.contracts import (
    Bookmark,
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


def _minimal_snapshot(profile) -> MarketSnapshot:
    return MarketSnapshot(
        snapshot_id="snap-1",
        sequence=0,
        session_id="sess-1",
        timestamp=datetime(2026, 1, 7, 10, 0, tzinfo=timezone.utc),
        asset=profile,
        market_bias=MarketBias.NEUTRAL,
        session_phase=SessionPhase.MIDDAY,
        market_regime=MarketRegime.RANGE,
        previous_regime=None,
        regime_transition=RegimeTransition.NONE,
        trend_strength=TrendStrength.SIDEWAYS,
        volatility=Volatility.NORMAL,
        market_structure=MarketStructure.MIXED,
        confidence=50,
        market_quality=55,
        trade_allowed=False,
        recommended_direction=Direction.NONE,
        recommended_strategies=[],
        risk=RiskRecommendation(
            position_size=PositionSize.ZERO,
            position_size_fraction=0.0,
            risk_percent=0.0,
            holding_time=HoldingTime.NONE,
            stop_loss_type=StopLossType.TIME_BASED,
            target_type=TargetType.FIXED_RR,
            max_trades_today=0,
            allow_reentry=False,
            allow_pyramiding=False,
            cooldown_minutes=60,
        ),
        reasons=["reason"],
        warnings=[],
    )


# ---------------------------------------------------------------------------
# Enum coverage
# ---------------------------------------------------------------------------


def test_replay_mode_values() -> None:
    assert {e.value for e in ReplayMode} == {
        "SINGLE_CANDLE", "STEP", "TIME_RANGE", "FULL_SESSION", "CONTINUOUS",
    }


def test_replay_event_kind_covers_lifecycle() -> None:
    values = {e.value for e in ReplayEventKind}
    for expected in {
        "REGIME_CHANGE", "TRANSITION", "BOOKMARK", "WARNING", "ERROR",
        "PAUSED", "RESUMED", "STOPPED", "HEALTH_VIOLATION",
    }:
        assert expected in values


def test_session_class_values() -> None:
    assert {e.value for e in SessionClass} == {
        "TREND_UP_DAY", "TREND_DOWN_DAY", "RANGE_DAY",
        "VOLATILE_DAY", "EVENT_DAY", "MIXED_DAY",
    }


# ---------------------------------------------------------------------------
# Round-trip through JSON
# ---------------------------------------------------------------------------


def test_replay_config_round_trip(replay_config: ReplayConfig) -> None:
    j = replay_config.model_dump_json()
    restored = ReplayConfig.model_validate_json(j)
    assert restored == replay_config


def test_replay_event_round_trip() -> None:
    original = ReplayEvent(
        kind=ReplayEventKind.REGIME_CHANGE,
        timestamp=datetime(2026, 1, 7, 10, 30, tzinfo=timezone.utc),
        sequence=5,
        payload={"from": "RANGE", "to": "TREND_UP"},
    )
    assert ReplayEvent.model_validate_json(original.model_dump_json()) == original


def test_bookmark_round_trip() -> None:
    bm = Bookmark(
        label="pre-break",
        timestamp=datetime(2026, 1, 7, 10, 15, tzinfo=timezone.utc),
        sequence=45,
        note="just before breakout",
        tags=["debug", "trend-up"],
    )
    assert Bookmark.model_validate_json(bm.model_dump_json()) == bm


def test_evaluation_trace_round_trip() -> None:
    trace = EvaluationTrace(
        layers=[
            LayerTrace(
                layer="context",
                output={"bias": "BULLISH"},
                features_read=["daily.close"],
                contributions={"slope": 12.5},
                reasons=["daily slope > threshold"],
                elapsed_us=120,
            )
        ],
        total_elapsed_us=120,
    )
    assert EvaluationTrace.model_validate_json(trace.model_dump_json()) == trace


def test_decision_trace_round_trip() -> None:
    dt = DecisionTrace(
        snapshot_id="snap-1",
        timestamp=datetime(2026, 1, 7, 10, 0, tzinfo=timezone.utc),
        evaluation=EvaluationTrace(),
    )
    assert DecisionTrace.model_validate_json(dt.model_dump_json()) == dt


def test_snapshot_diff_round_trip() -> None:
    diff = SnapshotDiff(
        a_timestamp=datetime(2026, 1, 7, 10, 0, tzinfo=timezone.utc),
        b_timestamp=datetime(2026, 1, 7, 10, 5, tzinfo=timezone.utc),
        snapshot_changes=[FieldChange(field="confidence", before=60, after=45)],
        feature_changes=[FeatureChange(key="hourly.adx", before=25.0, after=18.0, delta=-7.0)],
        contribution_changes=[
            LayerContributionChange(
                layer="trend",
                contributions_before={"adx": 30.0},
                contributions_after={"adx": 10.0},
            )
        ],
        reasons_added=["ADX fell below strong threshold"],
    )
    assert SnapshotDiff.model_validate_json(diff.model_dump_json()) == diff


def test_summary_round_trip() -> None:
    summary = ReplaySummary(
        session_date=date(2026, 1, 7),
        instrument="NIFTY-fixture",
        total_candles=375,
        avg_confidence=52.3,
    )
    assert ReplaySummary.model_validate_json(summary.model_dump_json()) == summary


def test_health_report_defaults_are_clean() -> None:
    health = ReplayHealthReport()
    assert health.point_in_time_violations == 0
    assert health.frozen_namespace_violations == 0
    assert health.future_leakage_incidents == []
    assert health.replay_health_score == 100


def test_benchmarks_round_trip() -> None:
    b = ReplayBenchmarks(
        wall_duration_ms=1200,
        snapshots_per_second=312.5,
        stages=[
            StageBenchmark(stage="feature_build", calls=375, total_us=900_000,
                           p50_us=2200, p95_us=3800, p99_us=4200, max_us=5000)
        ],
    )
    assert ReplayBenchmarks.model_validate_json(b.model_dump_json()) == b


def test_manifest_round_trip() -> None:
    m = ReplayManifest(
        replay_id="replay-1",
        created_at=datetime(2026, 1, 7, 4, 0, tzinfo=timezone.utc),
        engine_version="0.1.0",
        mie_version="0.1.0",
        feature_builder_version="0.1.0",
        config_hash="a" * 64,
        database_hash="b" * 64,
        strategies_config_hash=None,
        git_commit=None,
        python_version="3.10.12",
        platform="Linux-6.5",
    )
    assert ReplayManifest.model_validate_json(m.model_dump_json()) == m


def test_timeline_round_trip(nifty_profile) -> None:
    snap = _minimal_snapshot(nifty_profile)
    tl = ReplayTimeline(
        session_id="sess-1",
        instrument=nifty_profile.symbol,
        snapshots=[snap],
        traces=[
            DecisionTrace(
                snapshot_id=snap.snapshot_id,
                timestamp=snap.timestamp,
                evaluation=EvaluationTrace(),
            )
        ],
        events=[],
    )
    restored = ReplayTimeline.model_validate_json(tl.model_dump_json())
    assert restored.snapshots[0].snapshot_id == snap.snapshot_id
    assert restored.traces[0].snapshot_id == snap.snapshot_id


def test_timeline_rejects_misaligned_traces(nifty_profile) -> None:
    snap = _minimal_snapshot(nifty_profile)
    with pytest.raises(ValidationError):
        ReplayTimeline(
            session_id="s",
            instrument=nifty_profile.symbol,
            snapshots=[snap],
            traces=[
                DecisionTrace(
                    snapshot_id="a",
                    timestamp=snap.timestamp,
                    evaluation=EvaluationTrace(),
                ),
                DecisionTrace(
                    snapshot_id="b",
                    timestamp=snap.timestamp,
                    evaluation=EvaluationTrace(),
                ),
            ],
            events=[],
        )


def test_timeline_helpers(nifty_profile) -> None:
    a = _minimal_snapshot(nifty_profile).model_copy(update={
        "snapshot_id": "a",
        "timestamp": datetime(2026, 1, 7, 10, 0, tzinfo=timezone.utc),
        "market_regime": MarketRegime.RANGE,
    })
    b = _minimal_snapshot(nifty_profile).model_copy(update={
        "snapshot_id": "b",
        "timestamp": datetime(2026, 1, 7, 10, 5, tzinfo=timezone.utc),
        "market_regime": MarketRegime.BREAKOUT_UP,
    })
    tl = ReplayTimeline(
        session_id="s",
        instrument=nifty_profile.symbol,
        snapshots=[a, b],
        traces=[],
        events=[],
    )
    assert tl.snapshot_at(a.timestamp) is a
    assert tl.trace_at(a.timestamp) is None
    assert tl.snapshots_between(a.timestamp, b.timestamp) == [a, b]
    changes = tl.regime_changes()
    assert changes == [(b.timestamp, MarketRegime.RANGE, MarketRegime.BREAKOUT_UP)]


def test_knowledge_round_trip() -> None:
    k = ReplayKnowledge(
        replay_id="replay-1",
        session_id="s",
        instrument="fixture-symbol",
        session_date=date(2026, 1, 7),
        market_summary="Strong trend day",
        dominant_regime=MarketRegime.TREND_UP,
        regime_shares={MarketRegime.TREND_UP: 0.7, MarketRegime.RANGE: 0.3},
        volatility_profile={Volatility.NORMAL: 0.8, Volatility.HIGH: 0.2},
        dominant_session_phase=SessionPhase.TREND_HOURS,
        trade_allowed_share=0.55,
        session_class=SessionClass.TREND_UP_DAY,
    )
    assert ReplayKnowledge.model_validate_json(k.model_dump_json()) == k


def test_knowledge_share_out_of_range_rejected() -> None:
    with pytest.raises(ValidationError):
        ReplayKnowledge(
            replay_id="r",
            session_id="s",
            instrument="fixture-symbol",
            session_date=date(2026, 1, 7),
            dominant_regime=MarketRegime.RANGE,
            regime_shares={MarketRegime.RANGE: 1.5},  # invalid
            dominant_session_phase=SessionPhase.MIDDAY,
            session_class=SessionClass.RANGE_DAY,
        )


def test_replay_result_round_trip(replay_config, nifty_profile) -> None:
    result = ReplayResult(
        manifest=ReplayManifest(
            replay_id="replay-1",
            created_at=datetime(2026, 1, 7, 4, 0, tzinfo=timezone.utc),
            engine_version="0.1.0",
            mie_version="0.1.0",
            feature_builder_version="0.1.0",
            config_hash="a" * 64,
            database_hash="b" * 64,
            python_version="3.10.12",
            platform="Linux",
        ),
        config=replay_config,
        summary=ReplaySummary(),
        health=ReplayHealthReport(),
        benchmarks=ReplayBenchmarks(),
        knowledge=None,
        timeline=ReplayTimeline(
            session_id="s", instrument=nifty_profile.symbol,
            snapshots=[], traces=[], events=[],
        ),
    )
    restored = ReplayResult.model_validate_json(result.model_dump_json())
    assert restored.manifest == result.manifest


# ---------------------------------------------------------------------------
# ReplayContext (§7)
# ---------------------------------------------------------------------------


def test_context_defaults_align_with_replay_config(replay_config) -> None:
    from mre import ReplayContext

    ctx = ReplayContext(
        replay_id=replay_config.replay_id,
        session_id=replay_config.session_id,
        instrument=replay_config.instrument,
    )
    assert ctx.sequence == 0
    assert ctx.current_time is None
    assert ctx.previous_snapshot is None
    assert ctx.previous_store is None
    assert ctx.warnings == []
    assert ctx.errors == []
    assert ctx.metadata == {}
    assert ctx.running_summary.total_candles == 0
    assert ctx.running_health.point_in_time_violations == 0
    assert ctx.running_benchmarks.wall_duration_ms == 0


def test_context_is_mutable() -> None:
    from mre import ReplayContext

    ctx = ReplayContext(replay_id="r", session_id="s", instrument="x")
    ctx.sequence = 5
    ctx.warnings.append("something")
    ctx.metadata["strategy_state"] = {"foo": 1}
    assert ctx.sequence == 5
    assert ctx.warnings == ["something"]
    assert ctx.metadata == {"strategy_state": {"foo": 1}}
