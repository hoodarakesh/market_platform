"""M3 acceptance: range_pct / range_pct_avg reference tests — the feature
pair the ORB strategy rule (``tf5.range_pct >= tf5.range_pct_avg``) compares."""

from __future__ import annotations

import pandas as pd
import pytest

from mre.feature_builder.indicators import range_pct, range_pct_avg


def test_range_pct_matches_hand_computed_values() -> None:
    high = pd.Series([110.0, 105.0, 120.0])
    low = pd.Series([100.0, 100.0, 100.0])
    expected = [10.0, 5.0, 20.0]  # (high-low)/low * 100

    got = range_pct(high, low)
    for g, e in zip(got, expected, strict=True):
        assert g == pytest.approx(e)


def test_range_pct_handles_zero_low_without_crashing() -> None:
    high = pd.Series([10.0, 5.0])
    low = pd.Series([0.0, 2.0])
    result = range_pct(high, low)
    assert pd.isna(result.iloc[0])  # division by zero degrades to NaN, not a crash
    assert result.iloc[1] == pytest.approx(150.0)


def test_range_pct_avg_is_trailing_rolling_mean() -> None:
    series = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    window = 2
    expected = series.rolling(window=window, min_periods=1).mean()
    got = range_pct_avg(series, window)
    for g, e in zip(got, expected, strict=True):
        assert g == pytest.approx(e)


def test_range_pct_avg_causal_appending_future_does_not_change_past() -> None:
    series = pd.Series([1.0, 2.0, 3.0, 4.0])
    baseline = range_pct_avg(series, window=3)

    extended = pd.concat([series, pd.Series([999.0])], ignore_index=True)
    extended_result = range_pct_avg(extended, window=3)

    for g, e in zip(baseline, extended_result.iloc[: len(baseline)], strict=True):
        assert g == pytest.approx(e)


def test_range_pct_avg_rejects_non_positive_window() -> None:
    with pytest.raises(ValueError, match="positive"):
        range_pct_avg(pd.Series([1.0]), 0)
