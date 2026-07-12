"""Exponential moving average."""

from __future__ import annotations

import pandas as pd


def ema(close: pd.Series, period: int) -> pd.Series:
    """EMA via ``ewm(span=period, adjust=False)`` — the standard causal form.

    ``adjust=False`` is required for leakage-safety: the adjusted form
    computes a decaying weighted average that (for early samples) implicitly
    references normalization factors equivalent to seeing the whole series;
    ``adjust=False`` gives the textbook recursive EMA where
    ``ema[i] = alpha*close[i] + (1-alpha)*ema[i-1]``, depending only on
    ``close[<=i]``.
    """
    if period <= 0:
        raise ValueError(f"period must be positive, got {period}")
    return close.ewm(span=period, adjust=False).mean()


__all__ = ["ema"]
