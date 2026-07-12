"""Reference tests for the ordered ``market_type`` rules (§Ground Truth
Assistant heuristics)."""

from __future__ import annotations

from platform_contracts.ground_truth import MarketType

from benchmark_lab.ground_truth_assistant.heuristics.market_type import compute_market_type

_DEFAULTS = dict(
    has_event=False,
    gap_pct=0.0,
    gap_threshold_pct=0.5,
    reversal=None,
    trend_start=None,
    trend_move_pct=None,
    trend_move_threshold_pct=0.5,
    is_expiry_weekday=False,
)


def _classify(**overrides) -> MarketType:
    kwargs = {**_DEFAULTS, **overrides}
    return compute_market_type(**kwargs)


def test_event_wins_over_everything() -> None:
    assert (
        _classify(has_event=True, gap_pct=5.0, reversal="x", trend_start="x", is_expiry_weekday=True)
        is MarketType.EVENT
    )


def test_gap_up_before_reversal_and_trend() -> None:
    assert _classify(gap_pct=1.0, reversal="x", trend_start="x") is MarketType.GAP_UP


def test_gap_down() -> None:
    assert _classify(gap_pct=-1.0) is MarketType.GAP_DOWN


def test_gap_within_threshold_does_not_trigger() -> None:
    assert _classify(gap_pct=0.3) is not MarketType.GAP_UP
    assert _classify(gap_pct=-0.3) is not MarketType.GAP_DOWN


def test_reversal_before_trend() -> None:
    assert (
        _classify(reversal="10:15", trend_start="09:45", trend_move_pct=2.0) is MarketType.REVERSAL
    )


def test_trend_up() -> None:
    assert _classify(trend_start="09:45", trend_move_pct=0.8) is MarketType.TREND_UP


def test_trend_down() -> None:
    assert _classify(trend_start="09:45", trend_move_pct=-0.8) is MarketType.TREND_DOWN


def test_trend_start_without_sufficient_move_falls_through() -> None:
    # trend_start exists but the move is below threshold in both directions
    assert _classify(trend_start="09:45", trend_move_pct=0.1) is MarketType.RANGE


def test_expiry_drift_when_no_trend_but_expiry_day() -> None:
    assert _classify(is_expiry_weekday=True) is MarketType.EXPIRY_DRIFT


def test_range_is_the_fallback() -> None:
    assert _classify() is MarketType.RANGE
