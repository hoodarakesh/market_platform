"""M3 acceptance: ATR reference test — Wilder-smoothed true range, causal."""

from __future__ import annotations

import pandas as pd
import pytest

from mre.feature_builder.indicators import atr


def _hand_computed_atr(high, low, close, period):
    tr = [high[0] - low[0]]
    for i in range(1, len(high)):
        tr.append(
            max(
                high[i] - low[i],
                abs(high[i] - close[i - 1]),
                abs(low[i] - close[i - 1]),
            )
        )
    alpha = 1.0 / period
    smoothed = [tr[0]]
    for v in tr[1:]:
        smoothed.append(alpha * v + (1 - alpha) * smoothed[-1])
    return smoothed


def test_atr_matches_hand_computed_wilder_smoothing() -> None:
    high = [10.0, 11.0, 12.5, 12.0, 13.0]
    low = [9.0, 9.5, 11.0, 10.5, 11.5]
    close = [9.5, 10.5, 12.0, 11.0, 12.5]
    period = 3

    expected = _hand_computed_atr(high, low, close, period)
    got = atr(pd.Series(high), pd.Series(low), pd.Series(close), period)

    for g, e in zip(got, expected, strict=True):
        assert g == pytest.approx(e, rel=1e-9)


def test_atr_non_negative() -> None:
    high = pd.Series([10.0, 9.0, 11.0, 8.0])
    low = pd.Series([9.0, 8.5, 10.0, 7.5])
    close = pd.Series([9.5, 8.8, 10.5, 7.8])
    result = atr(high, low, close, period=2)
    assert (result >= 0).all()


def test_atr_causal_appending_future_does_not_change_past() -> None:
    high = pd.Series([10.0, 11.0, 12.5, 12.0, 13.0])
    low = pd.Series([9.0, 9.5, 11.0, 10.5, 11.5])
    close = pd.Series([9.5, 10.5, 12.0, 11.0, 12.5])
    baseline = atr(high, low, close, period=3)

    ext_high = pd.concat([high, pd.Series([999.0])], ignore_index=True)
    ext_low = pd.concat([low, pd.Series([1.0])], ignore_index=True)
    ext_close = pd.concat([close, pd.Series([500.0])], ignore_index=True)
    extended = atr(ext_high, ext_low, ext_close, period=3)

    for g, e in zip(baseline, extended.iloc[: len(baseline)], strict=True):
        assert g == pytest.approx(e)


def test_atr_rejects_non_positive_period() -> None:
    with pytest.raises(ValueError, match="positive"):
        atr(pd.Series([1.0]), pd.Series([0.5]), pd.Series([0.8]), 0)
