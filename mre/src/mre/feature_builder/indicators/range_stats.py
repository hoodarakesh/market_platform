"""Per-bar range% and its rolling baseline — feeds a breakout-expansion rule."""

from __future__ import annotations

import numpy as np
import pandas as pd


def range_pct(high: pd.Series, low: pd.Series) -> pd.Series:
    """Per-bar ``(high - low) / low * 100``. Purely elementwise — causal by
    construction (no cross-row dependency at all)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return ((high - low) / low.replace(0.0, np.nan)) * 100.0


def range_pct_avg(range_pct_series: pd.Series, window: int) -> pd.Series:
    """Trailing rolling mean of ``range_pct`` over ``window`` bars — the
    baseline a breakout rule compares the latest ``range_pct`` against."""
    if window <= 0:
        raise ValueError(f"window must be positive, got {window}")
    return range_pct_series.rolling(window=window, min_periods=1).mean()


__all__ = ["range_pct", "range_pct_avg"]
