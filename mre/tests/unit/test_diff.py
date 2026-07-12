"""M5 acceptance: hand-constructed snapshot pairs produce expected
``SnapshotDiff`` values; material-change thresholds are honored."""

from __future__ import annotations

from datetime import datetime, timezone

from mie.trace import EvaluationTrace, LayerTrace

from mre.contracts import DecisionTrace, MarketRegime, ReplayTimeline
from mre.timeline.diff import diff_snapshots


def _trace(snapshot_id: str, ts: datetime, contributions: dict) -> DecisionTrace:
    return DecisionTrace(
        snapshot_id=snapshot_id,
        timestamp=ts,
        evaluation=EvaluationTrace(
            layers=[LayerTrace(layer="trend", contributions=contributions)]
        ),
    )


# ---------------------------------------------------------------------------
# Scalar field diffs
# ---------------------------------------------------------------------------


def test_diff_detects_regime_change(make_snapshot) -> None:
    t1 = datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc)
    a = make_snapshot(timestamp=t1, market_regime=MarketRegime.RANGE, confidence=60)
    b = make_snapshot(timestamp=t2, market_regime=MarketRegime.BREAKOUT_UP, confidence=45)

    diff = diff_snapshots(a, b)

    changed_fields = {c.field: (c.before, c.after) for c in diff.snapshot_changes}
    assert changed_fields["market_regime"] == ("RANGE", "BREAKOUT_UP")
    assert changed_fields["confidence"] == (60, 45)


def test_diff_empty_when_snapshots_identical(make_snapshot) -> None:
    t1 = datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc)
    a = make_snapshot(timestamp=t1)
    b = make_snapshot(timestamp=t2)  # only timestamp differs

    diff = diff_snapshots(a, b)
    assert diff.snapshot_changes == []


def test_diff_reasons_and_warnings_added_removed(make_snapshot) -> None:
    t1 = datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc)
    a = make_snapshot(timestamp=t1, reasons=["r1", "r2"], warnings=["w1"])
    b = make_snapshot(timestamp=t2, reasons=["r2", "r3"], warnings=[])

    diff = diff_snapshots(a, b)
    assert diff.reasons_added == ["r3"]
    assert diff.reasons_removed == ["r1"]
    assert diff.warnings_added == []
    assert diff.warnings_removed == ["w1"]


# ---------------------------------------------------------------------------
# Trace-derived feature/contribution diffs
# ---------------------------------------------------------------------------


def test_contribution_change_recorded_when_layer_contributions_differ(make_snapshot) -> None:
    t1 = datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc)
    a = make_snapshot(timestamp=t1)
    b = make_snapshot(timestamp=t2)
    trace_a = _trace("a", t1, {"adx": 30.0})
    trace_b = _trace("b", t2, {"adx": 10.0})

    diff = diff_snapshots(a, b, trace_a, trace_b)

    assert len(diff.contribution_changes) == 1
    change = diff.contribution_changes[0]
    assert change.layer == "trend"
    assert change.contributions_before == {"adx": 30.0}
    assert change.contributions_after == {"adx": 10.0}


def test_material_feature_change_recorded_above_absolute_threshold(make_snapshot) -> None:
    t1 = datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc)
    a = make_snapshot(timestamp=t1)
    b = make_snapshot(timestamp=t2)
    trace_a = _trace("a", t1, {"adx": 30.0})
    trace_b = _trace("b", t2, {"adx": 10.0})  # delta 20, well above 0.5 absolute

    diff = diff_snapshots(
        a, b, trace_a, trace_b, material_change_relative_pct=1.0, material_change_absolute=0.5
    )

    keys = {fc.key: (fc.before, fc.after, fc.delta) for fc in diff.feature_changes}
    assert keys["trend.adx"] == (30.0, 10.0, -20.0)


def test_sub_threshold_feature_change_not_recorded(make_snapshot) -> None:
    t1 = datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc)
    a = make_snapshot(timestamp=t1)
    b = make_snapshot(timestamp=t2)
    trace_a = _trace("a", t1, {"adx": 30.0})
    trace_b = _trace("b", t2, {"adx": 30.001})  # tiny wiggle

    diff = diff_snapshots(
        a, b, trace_a, trace_b, material_change_relative_pct=1.0, material_change_absolute=0.5
    )

    assert diff.feature_changes == []
    # ...but the raw contribution dicts still differ, so contribution_changes
    # is not threshold-filtered the same way.
    assert diff.contribution_changes


def test_relative_threshold_fires_on_small_absolute_delta(make_snapshot) -> None:
    """A tiny base value with a big relative swing must still register even
    though the absolute delta is below the absolute threshold."""
    t1 = datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc)
    a = make_snapshot(timestamp=t1)
    b = make_snapshot(timestamp=t2)
    trace_a = _trace("a", t1, {"tiny": 0.10})
    trace_b = _trace("b", t2, {"tiny": 0.30})  # delta 0.20 (< 0.5 absolute) but +200% relative

    diff = diff_snapshots(
        a, b, trace_a, trace_b, material_change_relative_pct=1.0, material_change_absolute=0.5
    )
    keys = {fc.key for fc in diff.feature_changes}
    assert "trend.tiny" in keys


def test_appearing_feature_is_always_material(make_snapshot) -> None:
    t1 = datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc)
    a = make_snapshot(timestamp=t1)
    b = make_snapshot(timestamp=t2)
    trace_a = _trace("a", t1, {})
    trace_b = _trace("b", t2, {"new_feature": 5.0})

    diff = diff_snapshots(a, b, trace_a, trace_b)
    keys = {fc.key: fc for fc in diff.feature_changes}
    assert keys["trend.new_feature"].before is None
    assert keys["trend.new_feature"].after == 5.0
    assert keys["trend.new_feature"].delta is None


def test_no_traces_means_no_feature_or_contribution_changes(make_snapshot) -> None:
    t1 = datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc)
    a = make_snapshot(timestamp=t1, confidence=80)
    b = make_snapshot(timestamp=t2, confidence=20)

    diff = diff_snapshots(a, b)  # trace_a/trace_b default to None

    assert diff.feature_changes == []
    assert diff.contribution_changes == []
    assert diff.snapshot_changes  # scalar diff still works without traces


# ---------------------------------------------------------------------------
# ReplayTimeline.diff() integration
# ---------------------------------------------------------------------------


def test_replay_timeline_diff_delegates_correctly(make_snapshot) -> None:
    t1 = datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc)
    a = make_snapshot(timestamp=t1, market_regime=MarketRegime.RANGE)
    b = make_snapshot(timestamp=t2, market_regime=MarketRegime.TREND_UP)
    trace_a = _trace(a.snapshot_id, t1, {"adx": 12.0})
    trace_b = _trace(b.snapshot_id, t2, {"adx": 28.0})

    timeline = ReplayTimeline(
        session_id="s", instrument="fixture", snapshots=[a, b], traces=[trace_a, trace_b]
    )
    diff = timeline.diff(t1, t2)

    assert any(c.field == "market_regime" for c in diff.snapshot_changes)
    assert diff.feature_changes  # adx delta of 16 clears the default thresholds


def test_replay_timeline_diff_raises_for_unknown_timestamp(make_snapshot) -> None:
    t1 = datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)
    a = make_snapshot(timestamp=t1)
    timeline = ReplayTimeline(session_id="s", instrument="fixture", snapshots=[a])

    import pytest

    with pytest.raises(ValueError, match="no snapshot"):
        timeline.diff(t1, datetime(2026, 1, 8, 11, 0, tzinfo=timezone.utc))
