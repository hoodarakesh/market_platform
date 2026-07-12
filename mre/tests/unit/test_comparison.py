"""M8 acceptance: ``ReplayComparison`` metrics on hand-constructed replay
results — self-comparison yields zero divergence; exports validated."""

from __future__ import annotations

import csv
import json
from datetime import date, datetime, timedelta, timezone

import pytest
from mie.contracts import MarketBias, MarketRegime, RegimeTransition, StrategyScore

from mre.compare import ReplayComparison
from mre.config import CompareConfig
from mre.contracts import (
    ReplayBenchmarks,
    ReplayConfig,
    ReplayHealthReport,
    ReplayManifest,
    ReplayMode,
    ReplayResult,
    ReplayTimeline,
)
from mre.report.summary import build_summary


def _manifest(replay_id: str) -> ReplayManifest:
    return ReplayManifest(
        replay_id=replay_id,
        created_at=datetime(2026, 1, 8, 4, 0, tzinfo=timezone.utc),
        engine_version="0.1.0",
        mie_version="0.1.0",
        feature_builder_version="0.1.0",
        config_hash="a" * 64,
        database_hash="b" * 64,
        python_version="3.10.12",
        platform="Linux",
    )


def _config(nifty_profile, instrument: str, session_date: date, replay_id: str) -> ReplayConfig:
    return ReplayConfig(
        replay_id=replay_id,
        session_id=f"{replay_id}-session",
        instrument=instrument,
        asset_profile=nifty_profile,
        session_date=session_date,
        mode=ReplayMode.FULL_SESSION,
    )


def _result(
    nifty_profile,
    snapshots,
    *,
    instrument: str = "fixture-symbol",
    session_date: date = date(2026, 1, 8),
    replay_id: str = "replay-a",
) -> ReplayResult:
    timeline = ReplayTimeline(session_id=f"{replay_id}-session", instrument=instrument, snapshots=snapshots)
    return ReplayResult(
        manifest=_manifest(replay_id),
        config=_config(nifty_profile, instrument, session_date, replay_id),
        summary=build_summary(timeline),
        health=ReplayHealthReport(),
        benchmarks=ReplayBenchmarks(),
        knowledge=None,
        timeline=timeline,
    )


def _ts(i: int) -> datetime:
    return datetime(2026, 1, 8, 9, 15, tzinfo=timezone.utc) + timedelta(minutes=i)


# ---------------------------------------------------------------------------
# Alignment
# ---------------------------------------------------------------------------


def test_alignment_same_session(nifty_profile, make_snapshot) -> None:
    a = _result(nifty_profile, [make_snapshot(timestamp=_ts(0))], replay_id="a")
    b = _result(nifty_profile, [make_snapshot(timestamp=_ts(0))], replay_id="b")
    assert ReplayComparison(a, b).alignment() == "same_session"


def test_alignment_same_instrument_diff_day(nifty_profile, make_snapshot) -> None:
    a = _result(nifty_profile, [make_snapshot(timestamp=_ts(0))], session_date=date(2026, 1, 8), replay_id="a")
    b = _result(nifty_profile, [make_snapshot(timestamp=_ts(0))], session_date=date(2026, 1, 9), replay_id="b")
    assert ReplayComparison(a, b).alignment() == "same_instrument_diff_day"


def test_alignment_diff_instrument(nifty_profile, make_snapshot) -> None:
    a = _result(nifty_profile, [make_snapshot(timestamp=_ts(0))], instrument="fixture-a", replay_id="a")
    b = _result(nifty_profile, [make_snapshot(timestamp=_ts(0))], instrument="fixture-b", replay_id="b")
    assert ReplayComparison(a, b).alignment() == "diff_instrument"


# ---------------------------------------------------------------------------
# Self-comparison -> zero divergence
# ---------------------------------------------------------------------------


def test_self_comparison_yields_zero_divergence(nifty_profile, make_snapshot) -> None:
    snapshots = [
        make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.RANGE, confidence=60),
        make_snapshot(timestamp=_ts(1), market_regime=MarketRegime.TREND_UP, confidence=70),
        make_snapshot(timestamp=_ts(2), market_regime=MarketRegime.TREND_UP, confidence=75),
    ]
    a = _result(nifty_profile, snapshots, replay_id="a")
    b = _result(nifty_profile, snapshots, replay_id="b")
    cmp = ReplayComparison(a, b)

    assert cmp.divergence_points() == []
    assert cmp.regime_stability_delta() == 0.0
    assert cmp.confidence_stats_delta() == {
        "avg_confidence": 0.0,
        "max_confidence": 0.0,
        "min_confidence": 0.0,
    }
    assert cmp.quality_stats_delta() == {"avg_quality": 0.0}
    assert cmp.strategy_ranking_delta() == {}
    assert cmp.transition_rate_delta() == 0.0
    assert cmp.trend_detection_delay() == timedelta(0)

    summary = cmp.summary()
    assert summary.divergence_point_count == 0
    assert summary.alignment == "same_session"


# ---------------------------------------------------------------------------
# Divergence points + severity filtering
# ---------------------------------------------------------------------------


def test_regime_change_produces_divergence_point_above_default_severity(
    nifty_profile, make_snapshot
) -> None:
    a_snaps = [
        make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.RANGE),
        make_snapshot(timestamp=_ts(1), market_regime=MarketRegime.RANGE),
    ]
    b_snaps = [
        make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.RANGE),
        make_snapshot(timestamp=_ts(1), market_regime=MarketRegime.BREAKOUT_UP),
    ]
    a = _result(nifty_profile, a_snaps, replay_id="a")
    b = _result(nifty_profile, b_snaps, replay_id="b")
    cmp = ReplayComparison(a, b)

    points = cmp.divergence_points()  # default min_severity=20; regime flip=40
    assert len(points) == 1
    assert points[0].a_timestamp == _ts(1)


def test_small_change_below_severity_threshold_is_filtered_out(
    nifty_profile, make_snapshot
) -> None:
    a_snaps = [make_snapshot(timestamp=_ts(0), confidence=60, market_quality=50)]
    b_snaps = [make_snapshot(timestamp=_ts(0), confidence=61, market_quality=50)]  # tiny delta
    a = _result(nifty_profile, a_snaps, replay_id="a")
    b = _result(nifty_profile, b_snaps, replay_id="b")
    cmp = ReplayComparison(a, b)

    assert cmp.divergence_points(min_severity=20) == []
    # ...but it's not literally identical -- a low bar still finds it.
    assert cmp.divergence_points(min_severity=1) != []


def test_divergence_points_empty_outside_same_session(nifty_profile, make_snapshot) -> None:
    a = _result(
        nifty_profile,
        [make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.RANGE)],
        session_date=date(2026, 1, 8),
        replay_id="a",
    )
    b = _result(
        nifty_profile,
        [make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.BREAKOUT_UP)],
        session_date=date(2026, 1, 9),
        replay_id="b",
    )
    assert ReplayComparison(a, b).divergence_points() == []


def test_custom_compare_config_changes_severity(nifty_profile, make_snapshot) -> None:
    a_snaps = [make_snapshot(timestamp=_ts(0), market_bias=MarketBias.BULLISH)]
    b_snaps = [make_snapshot(timestamp=_ts(0), market_bias=MarketBias.BEARISH)]
    a = _result(nifty_profile, a_snaps, replay_id="a")
    b = _result(nifty_profile, b_snaps, replay_id="b")

    lenient = CompareConfig(bias_change_weight=5.0)
    strict = CompareConfig(bias_change_weight=100.0)

    assert ReplayComparison(a, b, compare_config=lenient).divergence_points(min_severity=20) == []
    assert len(ReplayComparison(a, b, compare_config=strict).divergence_points(min_severity=20)) == 1


# ---------------------------------------------------------------------------
# Other metrics
# ---------------------------------------------------------------------------


def test_strategy_ranking_delta(nifty_profile, make_snapshot) -> None:
    def _score(name: str) -> StrategyScore:
        return StrategyScore(
            strategy=name, score=80, confidence=70, matched_rules=["r1"], missing_rules=[]
        )

    a_snaps = [
        make_snapshot(timestamp=_ts(0), recommended_strategies=[_score("strat_x")]),
        make_snapshot(timestamp=_ts(1), recommended_strategies=[_score("strat_x")]),
    ]
    b_snaps = [
        make_snapshot(timestamp=_ts(0), recommended_strategies=[_score("strat_y")]),
        make_snapshot(timestamp=_ts(1), recommended_strategies=[_score("strat_x")]),
    ]
    a = _result(nifty_profile, a_snaps, replay_id="a")
    b = _result(nifty_profile, b_snaps, replay_id="b")

    delta = ReplayComparison(a, b).strategy_ranking_delta()
    assert delta["strat_x"] == pytest.approx(-0.5)
    assert delta["strat_y"] == pytest.approx(0.5)


def test_transition_rate_delta(nifty_profile, make_snapshot) -> None:
    a_snaps = [
        make_snapshot(timestamp=_ts(0), regime_transition=RegimeTransition.NONE),
        make_snapshot(timestamp=_ts(1), regime_transition=RegimeTransition.NONE),
    ]
    b_snaps = [
        make_snapshot(timestamp=_ts(0), regime_transition=RegimeTransition.RANGE_TO_BREAKOUT),
        make_snapshot(timestamp=_ts(1), regime_transition=RegimeTransition.NONE),
    ]
    a = _result(nifty_profile, a_snaps, replay_id="a")
    b = _result(nifty_profile, b_snaps, replay_id="b")

    assert ReplayComparison(a, b).transition_rate_delta() == pytest.approx(0.5)


def test_trend_detection_delay_positive_when_b_detects_later(nifty_profile, make_snapshot) -> None:
    a_snaps = [
        make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.TREND_UP),
        make_snapshot(timestamp=_ts(1), market_regime=MarketRegime.TREND_UP),
    ]
    b_snaps = [
        make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.RANGE),
        make_snapshot(timestamp=_ts(1), market_regime=MarketRegime.TREND_UP),
    ]
    a = _result(nifty_profile, a_snaps, replay_id="a")
    b = _result(nifty_profile, b_snaps, replay_id="b")

    assert ReplayComparison(a, b).trend_detection_delay() == timedelta(minutes=1)


def test_trend_detection_delay_none_when_one_side_has_no_trend(
    nifty_profile, make_snapshot
) -> None:
    a_snaps = [make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.RANGE)]
    b_snaps = [make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.TREND_UP)]
    a = _result(nifty_profile, a_snaps, replay_id="a")
    b = _result(nifty_profile, b_snaps, replay_id="b")

    assert ReplayComparison(a, b).trend_detection_delay() is None


def test_trend_detection_delay_none_across_days(nifty_profile, make_snapshot) -> None:
    a = _result(
        nifty_profile,
        [make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.TREND_UP)],
        session_date=date(2026, 1, 8),
        replay_id="a",
    )
    b = _result(
        nifty_profile,
        [make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.TREND_UP)],
        session_date=date(2026, 1, 9),
        replay_id="b",
    )
    assert ReplayComparison(a, b).trend_detection_delay() is None


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------


def _ab_with_divergence(nifty_profile, make_snapshot):
    a_snaps = [
        make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.RANGE),
        make_snapshot(timestamp=_ts(1), market_regime=MarketRegime.RANGE),
    ]
    b_snaps = [
        make_snapshot(timestamp=_ts(0), market_regime=MarketRegime.RANGE),
        make_snapshot(timestamp=_ts(1), market_regime=MarketRegime.BREAKOUT_UP),
    ]
    a = _result(nifty_profile, a_snaps, replay_id="a")
    b = _result(nifty_profile, b_snaps, replay_id="b")
    return ReplayComparison(a, b)


def test_export_json_contains_summary_and_divergence_points(
    nifty_profile, make_snapshot, tmp_path
) -> None:
    cmp = _ab_with_divergence(nifty_profile, make_snapshot)
    path = cmp.export(tmp_path / "cmp.json", fmt="json")
    payload = json.loads(path.read_text())

    assert payload["summary"]["replay_id_a"] == "a"
    assert payload["summary"]["replay_id_b"] == "b"
    assert payload["summary"]["divergence_point_count"] == 1
    assert len(payload["divergence_points"]) == 1


def test_export_csv_round_trips_diff_json_column(nifty_profile, make_snapshot, tmp_path) -> None:
    from mre.contracts import SnapshotDiff

    cmp = _ab_with_divergence(nifty_profile, make_snapshot)
    path = cmp.export(tmp_path / "cmp.csv", fmt="csv")

    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))

    assert len(rows) == 1
    assert float(rows[0]["severity"]) >= 20.0
    diff = SnapshotDiff.model_validate_json(rows[0]["diff_json"])
    assert diff.a_timestamp == _ts(1)


def test_export_html_contains_key_content(nifty_profile, make_snapshot, tmp_path) -> None:
    cmp = _ab_with_divergence(nifty_profile, make_snapshot)
    path = cmp.export(tmp_path / "cmp.html", fmt="html")
    text = path.read_text()

    assert "<table>" in text
    assert "Divergence points" in text
    assert "a</h1>" in text or "vs" in text


def test_export_unknown_format_raises(nifty_profile, make_snapshot, tmp_path) -> None:
    cmp = _ab_with_divergence(nifty_profile, make_snapshot)
    with pytest.raises(ValueError, match="unknown export format"):
        cmp.export(tmp_path / "cmp.xml", fmt="xml")
