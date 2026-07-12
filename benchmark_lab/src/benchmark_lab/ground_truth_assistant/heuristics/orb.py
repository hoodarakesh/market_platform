"""Opening range + confirmed breakout heuristics (§Ground Truth Assistant
heuristics: actual_orb_end, actual_breakout).

Pure functions on OHLC (a pandas DataFrame of 5-minute bars, session-
anchored via ``mre.feature_builder.alignment.resample_ohlcv``) + config.
Zero MIE imports — see the package docstring in ``__init__.py``.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    import pandas as pd

Direction = Literal["up", "down"]


def compute_orb_end(session_open: time, opening_range_minutes: int) -> time:
    anchor = datetime.combine(datetime(2000, 1, 1), session_open) + timedelta(
        minutes=opening_range_minutes
    )
    return anchor.time()


def compute_orb_levels(
    five_min_bars: pd.DataFrame, session_date, session_open: time, orb_end: time
) -> tuple[float, float] | tuple[None, None]:
    """``(orb_high, orb_low)`` from every 5-minute bucket in
    ``[session_open, orb_end)``. ``None, None`` if no bars fall in that
    window (e.g. a session with no data)."""
    tz = five_min_bars.index.tz if len(five_min_bars.index) else None
    start = datetime.combine(session_date, session_open).replace(tzinfo=tz)
    end = datetime.combine(session_date, orb_end).replace(tzinfo=tz)
    window = five_min_bars[(five_min_bars.index >= start) & (five_min_bars.index < end)]
    if window.empty:
        return None, None
    return float(window["high"].max()), float(window["low"].min())


def compute_breakout(
    five_min_bars: pd.DataFrame,
    session_date,
    orb_end: time,
    orb_high: float,
    orb_low: float,
    *,
    confirmation_window_minutes: int,
    confirmation_candles: int,
) -> tuple[time | None, Direction | None]:
    """The first 5-min bar close strictly after ``orb_end`` that closes
    outside the ORB range and is confirmed by at least
    ``confirmation_candles`` further closes on the same side within
    ``confirmation_window_minutes``. ``(None, None)`` if no such bar exists.
    """
    tz = five_min_bars.index.tz if len(five_min_bars.index) else None
    orb_end_ts = datetime.combine(session_date, orb_end).replace(tzinfo=tz)
    candidates = five_min_bars[five_min_bars.index > orb_end_ts]
    if candidates.empty:
        return None, None

    rows = list(candidates.itertuples())
    for i, bar in enumerate(rows):
        if bar.close > orb_high:
            side: Direction = "up"
        elif bar.close < orb_low:
            side = "down"
        else:
            continue

        window_end = bar.Index + timedelta(minutes=confirmation_window_minutes)
        confirming = 0
        for later in rows[i + 1 :]:
            if later.Index > window_end:
                break
            if (side == "up" and later.close > orb_high) or (
                side == "down" and later.close < orb_low
            ):
                confirming += 1
        if confirming >= confirmation_candles:
            return bar.Index.time(), side

    return None, None


__all__ = ["compute_orb_end", "compute_orb_levels", "compute_breakout"]
