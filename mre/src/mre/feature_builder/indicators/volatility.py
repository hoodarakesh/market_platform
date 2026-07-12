"""Average True Range — Wilder's smoothing."""

from __future__ import annotations

import numpy as np
import pandas as pd


def atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder-smoothed ATR.

    True range at ``i`` uses ``close[i-1]`` (previous close) — still causal,
    since ``i-1 <= i``. Smoothing uses ``ewm(alpha=1/period, adjust=False)``,
    Wilder's classic recursive form, which only references
    ``true_range[<=i]``.
    """
    if period <= 0:
        raise ValueError(f"period must be positive, got {period}")
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    # First bar has no previous close; true range degrades to high-low.
    tr.iloc[0] = (high.iloc[0] - low.iloc[0]) if len(tr) else np.nan
    return tr.ewm(alpha=1.0 / period, adjust=False).mean()


__all__ = ["atr"]
