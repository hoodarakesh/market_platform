"""Trend start/end/reversal heuristics (§Ground Truth Assistant heuristics:
actual_trend_start, actual_trend_end, actual_reversal).

Operates on a tf15 DataFrame already carrying ``ema9``/``ema20``/``ema50``/
``adx`` columns (computed by the caller via ``mre.feature_builder.indicators``
— see ``assistant.py``). Zero MIE imports.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .orb import Direction

if TYPE_CHECKING:
    import pandas as pd


def _direction_at(row, adx_threshold: float) -> Direction | None:
    if row.ema9 > row.ema20 > row.ema50 and row.adx >= adx_threshold:
        return "up"
    if row.ema9 < row.ema20 < row.ema50 and row.adx >= adx_threshold:
        return "down"
    return None


def compute_trend_start(
    tf15: pd.DataFrame, *, adx_threshold: float
) -> tuple[pd.Timestamp | None, Direction | None]:
    """The first tf15 bar of the first run of >= 2 consecutive bars sharing
    the same EMA-ordering + ADX-threshold direction. ``(None, None)`` if
    that never holds anywhere in the frame.
    """
    rows = list(tf15.itertuples())
    for i in range(len(rows) - 1):
        d0 = _direction_at(rows[i], adx_threshold)
        if d0 is None:
            continue
        d1 = _direction_at(rows[i + 1], adx_threshold)
        if d1 == d0:
            return rows[i].Index, d0
    return None, None


def compute_trend_end(
    tf15: pd.DataFrame, trend_start: pd.Timestamp, direction: Direction, *, session_close_ts
) -> pd.Timestamp:
    """The first tf15 bar after ``trend_start`` where EMA9 crosses back
    through EMA20 opposite ``direction``. Falls back to ``session_close_ts``
    (the session's ``actual_close``) if that never happens.
    """
    after = tf15[tf15.index > trend_start]
    for row in after.itertuples():
        if direction == "up" and row.ema9 < row.ema20:
            return row.Index
        if direction == "down" and row.ema9 > row.ema20:
            return row.Index
    return session_close_ts


def compute_reversal(
    tf15: pd.DataFrame,
    trend_end: pd.Timestamp,
    first_direction: Direction,
    *,
    adx_threshold: float,
) -> pd.Timestamp | None:
    """Non-null only if a second, opposite-direction trend_start exists
    at or after ``trend_end``. Returns that second trend_start's timestamp.

    Inclusive of ``trend_end`` itself: the bar where EMA9 crosses back
    through EMA20 is naturally also eligible to be the first bar of the
    opposite trend's confirming pair -- a V-shaped reversal often pivots
    on exactly that bar, not the one after it.
    """
    after = tf15[tf15.index >= trend_end]
    if after.empty:
        return None
    second_start, second_direction = compute_trend_start(after, adx_threshold=adx_threshold)
    if second_start is not None and second_direction != first_direction:
        return second_start
    return None


__all__ = ["compute_trend_start", "compute_trend_end", "compute_reversal"]
