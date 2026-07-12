"""Session-anchored VWAP + a crossing counter.

Index instruments report ``volume=0`` on every bar (see the DB interface
doc §2/§4.3) — true volume-weighted price is undefined for them. Rather
than divide by zero, this falls back to an unweighted cumulative mean of
the typical price within the session, which keeps the feature deterministic
and still "path dependent" (unlike just echoing ``close``), while staying
honest that no real volume weighting occurred.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def vwap(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
    session_date: pd.Series,
) -> pd.Series:
    """Cumulative intraday VWAP, resetting at each session boundary.

    ``session_date`` labels each row with its trading-day key (any hashable,
    typically a ``date``); the cumulative sums reset whenever it changes.
    Falls back to a running mean of typical price when cumulative volume for
    the session is (or has been) zero throughout.
    """
    typical = (high + low + close) / 3.0
    pv = typical * volume

    session_change = session_date.ne(session_date.shift(1))
    group_id = session_change.cumsum()

    cum_pv = pv.groupby(group_id).cumsum()
    cum_vol = volume.groupby(group_id).cumsum()
    cum_count = pd.Series(np.arange(len(typical)), index=typical.index)
    cum_count = cum_count - cum_count.groupby(group_id).transform("min")
    cum_typical_sum = typical.groupby(group_id).cumsum()

    with np.errstate(divide="ignore", invalid="ignore"):
        weighted = cum_pv / cum_vol.replace(0.0, np.nan)
    fallback = cum_typical_sum / (cum_count + 1)
    return weighted.where(cum_vol > 0, fallback)


def vwap_cross_count(close: pd.Series, vwap_series: pd.Series, window: int) -> pd.Series:
    """Rolling count of sign changes of ``close - vwap`` over ``window`` bars.

    A causal rolling computation: ``result[i]`` only looks at
    ``(close - vwap)[i-window+1 : i+1]``.
    """
    if window <= 1:
        raise ValueError(f"window must be > 1, got {window}")
    diff_sign = np.sign((close - vwap_series).to_numpy())
    sign_series = pd.Series(diff_sign, index=close.index)
    changed = sign_series.diff().fillna(0.0).ne(0.0).astype(int)
    return changed.rolling(window=window, min_periods=1).sum()


__all__ = ["vwap", "vwap_cross_count"]
