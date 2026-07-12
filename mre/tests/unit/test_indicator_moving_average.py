"""M3 acceptance: EMA reference test — matches the textbook recursive formula
and never looks ahead."""

from __future__ import annotations

import pandas as pd
import pytest

from mre.feature_builder.indicators import ema


def test_ema_matches_hand_computed_recursion() -> None:
    close = pd.Series([10.0, 11.0, 12.0, 11.0, 13.0])
    period = 3
    alpha = 2.0 / (period + 1)

    expected = [10.0]
    for price in close.iloc[1:]:
        expected.append(alpha * price + (1 - alpha) * expected[-1])

    got = ema(close, period)
    for g, e in zip(got, expected, strict=True):
        assert g == pytest.approx(e, rel=1e-9)


def test_ema_causal_appending_future_does_not_change_past() -> None:
    close = pd.Series([10.0, 11.0, 12.0, 11.0, 13.0])
    baseline = ema(close, 5)

    extended = pd.concat([close, pd.Series([999.0, 1.0])], ignore_index=True)
    extended_result = ema(extended, 5)

    for g, e in zip(baseline, extended_result.iloc[: len(baseline)], strict=True):
        assert g == pytest.approx(e)


def test_ema_rejects_non_positive_period() -> None:
    with pytest.raises(ValueError, match="positive"):
        ema(pd.Series([1.0, 2.0]), 0)
