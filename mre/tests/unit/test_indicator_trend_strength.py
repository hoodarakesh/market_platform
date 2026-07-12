"""M3 acceptance: ADX reference test.

ADX's Wilder recursion is too involved to hand-verify digit-by-digit
reliably, so this locks down its defining properties instead: bounded in
[0, 100], a genuinely trending series scores higher than a flat one, the
slope is a plain first difference, and nothing here looks ahead.
"""

from __future__ import annotations

import pandas as pd
import pytest

from mre.feature_builder.indicators import adx


def _trending_series(n: int, step: float = 1.0, start: float = 100.0):
    close = pd.Series([start + i * step for i in range(n)])
    high = close + 0.5
    low = close - 0.5
    return high, low, close


def _flat_series(n: int, start: float = 100.0):
    close = pd.Series([start] * n)
    high = close + 0.1
    low = close - 0.1
    return high, low, close


def test_adx_bounded_0_to_100() -> None:
    high, low, close = _trending_series(30)
    adx_series, _ = adx(high, low, close, period=14)
    valid = adx_series.dropna()
    assert (valid >= 0).all()
    assert (valid <= 100).all()


def test_adx_trending_scores_higher_than_flat() -> None:
    t_high, t_low, t_close = _trending_series(30, step=2.0)
    f_high, f_low, f_close = _flat_series(30)

    trending_adx, _ = adx(t_high, t_low, t_close, period=14)
    flat_adx, _ = adx(f_high, f_low, f_close, period=14)

    assert trending_adx.iloc[-1] > flat_adx.iloc[-1]


def test_adx_slope_is_first_difference() -> None:
    high, low, close = _trending_series(20)
    adx_series, adx_slope = adx(high, low, close, period=10)
    expected_slope = adx_series.diff()
    for g, e in zip(adx_slope, expected_slope, strict=True):
        if pd.isna(g) and pd.isna(e):
            continue
        assert g == pytest.approx(e)


def test_adx_causal_appending_future_does_not_change_past() -> None:
    high, low, close = _trending_series(25)
    baseline_adx, baseline_slope = adx(high, low, close, period=14)

    ext_high = pd.concat([high, pd.Series([999.0])], ignore_index=True)
    ext_low = pd.concat([low, pd.Series([1.0])], ignore_index=True)
    ext_close = pd.concat([close, pd.Series([500.0])], ignore_index=True)
    extended_adx, extended_slope = adx(ext_high, ext_low, ext_close, period=14)

    for g, e in zip(baseline_adx, extended_adx.iloc[: len(baseline_adx)], strict=True):
        assert g == pytest.approx(e)
    for g, e in zip(baseline_slope, extended_slope.iloc[: len(baseline_slope)], strict=True):
        if pd.isna(g) and pd.isna(e):
            continue
        assert g == pytest.approx(e)


def test_adx_rejects_non_positive_period() -> None:
    high, low, close = _trending_series(5)
    with pytest.raises(ValueError, match="positive"):
        adx(high, low, close, period=0)
