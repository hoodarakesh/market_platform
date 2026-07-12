"""Relative Strength Index — Wilder's smoothing."""

from __future__ import annotations

import numpy as np
import pandas as pd


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder RSI: average-gain / average-loss over ``period``, Wilder-smoothed.

    ``delta = close.diff()`` at ``i`` depends only on ``close[i-1], close[i]``.
    Gains/losses are Wilder-smoothed the same way ATR is — causal by
    construction. Where average loss is zero, RSI saturates to 100 rather
    than dividing by zero.
    """
    if period <= 0:
        raise ValueError(f"period must be positive, got {period}")
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)

    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    result = 100.0 - (100.0 / (1.0 + rs))
    # Zero average loss => no down moves => RSI saturates at 100.
    result = result.where(avg_loss != 0.0, 100.0)
    return result


__all__ = ["rsi"]
