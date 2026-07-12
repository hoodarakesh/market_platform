"""Average Directional Index (+ its slope) — Wilder's smoothing."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .volatility import atr as _atr


def adx(
    high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14
) -> tuple[pd.Series, pd.Series]:
    """Wilder ADX and its first difference (``adx_slope``).

    Directional movement (+DM/-DM) at ``i`` depends only on ``high[i-1:i+1]``
    / ``low[i-1:i+1]`` — causal. Smoothing is Wilder's recursive form via
    ``ewm(alpha=1/period, adjust=False)``, same as ATR/RSI. ``adx_slope`` is
    a plain first difference (``adx.diff()``), also causal.
    """
    if period <= 0:
        raise ValueError(f"period must be positive, got {period}")

    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)

    tr_smoothed = _atr(high, low, close, period) * period  # undo ATR's averaging
    plus_dm_smoothed = plus_dm.ewm(alpha=1.0 / period, adjust=False).mean() * period
    minus_dm_smoothed = minus_dm.ewm(alpha=1.0 / period, adjust=False).mean() * period

    tr_safe = tr_smoothed.replace(0.0, np.nan)
    plus_di = 100.0 * (plus_dm_smoothed / tr_safe)
    minus_di = 100.0 * (minus_dm_smoothed / tr_safe)

    di_sum = (plus_di + minus_di).replace(0.0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / di_sum
    dx = dx.fillna(0.0)

    adx_series = dx.ewm(alpha=1.0 / period, adjust=False).mean()
    adx_slope = adx_series.diff()
    return adx_series, adx_slope


__all__ = ["adx"]
