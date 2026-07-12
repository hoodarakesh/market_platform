"""M3 acceptance: VWAP reference test — cumulative session-anchored, plus the
zero-volume fallback path index instruments require (see module docstring
in ``mre.feature_builder.indicators.volume_price``)."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from mre.feature_builder.indicators import vwap, vwap_cross_count


def test_vwap_matches_hand_computed_weighted_average() -> None:
    high = pd.Series([10.0, 11.0, 12.0, 11.0])
    low = pd.Series([9.0, 10.0, 11.0, 10.0])
    close = pd.Series([9.5, 10.5, 11.5, 10.5])
    volume = pd.Series([100, 200, 100, 50])
    session = pd.Series([date(2026, 1, 5)] * 4)

    typical = (high + low + close) / 3.0
    pv = typical * volume
    expected = (pv.cumsum() / volume.cumsum()).tolist()

    got = vwap(high, low, close, volume, session).tolist()
    for g, e in zip(got, expected, strict=True):
        assert g == pytest.approx(e)


def test_vwap_resets_at_session_boundary() -> None:
    high = pd.Series([10.0, 10.0, 20.0, 20.0])
    low = pd.Series([9.0, 9.0, 19.0, 19.0])
    close = pd.Series([9.5, 9.5, 19.5, 19.5])
    volume = pd.Series([100, 100, 100, 100])
    session = pd.Series(
        [date(2026, 1, 5), date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 6)]
    )

    result = vwap(high, low, close, volume, session)
    # Day 2's first VWAP value must equal day 2's own typical price, not a
    # continuation of day 1's cumulative average.
    day2_first_typical = (high.iloc[2] + low.iloc[2] + close.iloc[2]) / 3.0
    assert result.iloc[2] == pytest.approx(day2_first_typical)


def test_vwap_falls_back_to_typical_price_mean_when_volume_is_zero() -> None:
    """Index instruments report volume=0 on every bar — VWAP must not divide
    by zero; it falls back to a running mean of typical price."""
    high = pd.Series([10.0, 12.0, 11.0])
    low = pd.Series([9.0, 10.0, 10.0])
    close = pd.Series([9.5, 11.0, 10.5])
    volume = pd.Series([0, 0, 0])
    session = pd.Series([date(2026, 1, 5)] * 3)

    typical = (high + low + close) / 3.0
    expected_running_mean = typical.expanding().mean()

    result = vwap(high, low, close, volume, session)
    for g, e in zip(result, expected_running_mean, strict=True):
        assert g == pytest.approx(e)


def test_vwap_cross_count_counts_sign_changes() -> None:
    close = pd.Series([10.5, 11.0, 9.0, 12.0, 8.0])
    vwap_series = pd.Series([10.0, 10.0, 10.0, 10.0, 10.0])  # flat reference
    # close - vwap: [+0.5, +1, -1, +2, -2] -> sign sequence [+,+,-,+,-].
    # Changes at idx2 (+->-), idx3 (-->+), idx4 (+->-) — 3 changes.
    result = vwap_cross_count(close, vwap_series, window=5)
    assert result.iloc[-1] == 3


def test_vwap_cross_count_rejects_tiny_window() -> None:
    with pytest.raises(ValueError, match="window"):
        vwap_cross_count(pd.Series([1.0]), pd.Series([1.0]), window=1)
