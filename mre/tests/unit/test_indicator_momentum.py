"""M3 acceptance: RSI reference test — Wilder-smoothed gain/loss, bounded [0,100]."""

from __future__ import annotations

import pandas as pd
import pytest

from mre.feature_builder.indicators import rsi


def _hand_computed_rsi(closes, period):
    """Mirrors pandas ``ewm(alpha=1/period, adjust=False)``: the recursion
    seeds at the first valid (non-NaN) observation rather than pre-smoothing
    it against an assumed-zero prior state."""
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    alpha = 1.0 / period
    gains = [max(d, 0.0) for d in deltas]
    losses = [max(-d, 0.0) for d in deltas]

    avg_gain = [gains[0]]
    avg_loss = [losses[0]]
    for g, loss in zip(gains[1:], losses[1:], strict=True):
        avg_gain.append(alpha * g + (1 - alpha) * avg_gain[-1])
        avg_loss.append(alpha * loss + (1 - alpha) * avg_loss[-1])

    values = [None]  # position 0 undefined (delta() has no prior close)
    for ag, al in zip(avg_gain, avg_loss, strict=True):
        if al == 0:
            values.append(100.0)
        else:
            rs = ag / al
            values.append(100.0 - 100.0 / (1.0 + rs))
    return values


def test_rsi_matches_hand_computed_wilder_smoothing() -> None:
    closes = [44.0, 44.5, 44.25, 44.75, 45.0, 44.5, 44.0]
    period = 3
    expected = _hand_computed_rsi(closes, period)

    got = rsi(pd.Series(closes), period)
    for g, e in zip(got.iloc[1:], expected[1:], strict=True):
        assert g == pytest.approx(e, rel=1e-9)


def test_rsi_bounded_0_to_100() -> None:
    closes = pd.Series([100.0, 102.0, 99.0, 105.0, 95.0, 110.0, 90.0])
    result = rsi(closes, period=3).dropna()
    assert (result >= 0).all()
    assert (result <= 100).all()


def test_rsi_saturates_at_100_for_pure_uptrend() -> None:
    closes = pd.Series([float(i) for i in range(1, 10)])  # strictly increasing
    result = rsi(closes, period=3)
    assert result.iloc[-1] == pytest.approx(100.0)


def test_rsi_rejects_non_positive_period() -> None:
    with pytest.raises(ValueError, match="positive"):
        rsi(pd.Series([1.0, 2.0]), 0)
