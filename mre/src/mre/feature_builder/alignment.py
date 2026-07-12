"""Cross-timeframe alignment rules (§6, CLAUDE.md point-in-time correctness).

All resampling is session-anchored, not calendar-anchored: NSE opens at
09:15, so a hypothetical "hourly" candle set must bucket as
``[09:15, 10:15), [10:15, 11:15), ...`` rather than wall-clock hour
boundaries. Bucket labels are the bucket's **start** timestamp, and every
bucket is built only from bars strictly inside it — never a following bar —
so resampling can never look ahead.

The other rule enforced here: **today's daily bar is not included in the
daily namespace until session close.** If ``as_of`` falls before the
session's close time, the caller must use *yesterday's* close, not a
partially-formed bar for today.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pandas as pd

# Minutes-per-bucket for the two derived intraday timeframes MIE consumes.
# ("hourly" buckets are 60 minutes: MIE's raw key namespace is named
# `hourly.*` even though NSE's actual hour buckets don't land on the clock
# hour — see module docstring.)
TF5_MINUTES = 5
TF15_MINUTES = 15
HOURLY_MINUTES = 60


def resample_ohlcv(
    minute_bars: pd.DataFrame,
    bucket_minutes: int,
    session_open: time,
) -> pd.DataFrame:
    """Resample 1-minute OHLCV bars into ``bucket_minutes``-wide buckets.

    ``minute_bars`` must have a ``DatetimeIndex`` and columns
    ``open, high, low, close, volume, open_interest``, sorted ascending.
    Buckets are anchored to ``session_open`` per calendar day so a 60-minute
    "hourly" bucket starting at 09:15 spans ``[09:15, 10:15)`` regardless of
    wall-clock hour boundaries.

    Returns a DataFrame indexed by each bucket's start timestamp. Only
    buckets with at least one contributing bar are included — no
    forward-filled or synthetic bars.
    """
    if minute_bars.empty:
        return minute_bars.copy()

    def _bucket_start(ts: pd.Timestamp) -> pd.Timestamp:
        day_open = ts.normalize() + timedelta(
            hours=session_open.hour, minutes=session_open.minute
        )
        elapsed = (ts - day_open).total_seconds() / 60.0
        bucket_index = int(elapsed // bucket_minutes)
        return day_open + timedelta(minutes=bucket_index * bucket_minutes)

    buckets = minute_bars.index.map(_bucket_start)
    grouped = minute_bars.groupby(buckets)
    out = grouped.agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        open_interest=("open_interest", "last"),
    )
    out.index.name = "timestamp"
    return out.sort_index()


def daily_cutoff_date(as_of: datetime, session_close: time) -> date:
    """The last calendar date whose daily bar may appear in ``daily.*``.

    If ``as_of`` is before ``session_close`` on its own date, that date's
    daily bar isn't final yet — the cutoff is the previous calendar day.
    Otherwise (at or after close), the current date's bar is usable.

    This does not know about holidays/weekends; callers combine it with
    ``trading_days()`` from the repository to skip non-trading dates.
    """
    # Compare naive time-of-day only: the caller is expected to hand in
    # ``as_of`` already localized to the asset's own timezone (same
    # convention MIE's SessionAnalyzer uses), so a naive comparison of the
    # wall-clock time is correct and avoids tz-aware/naive comparison pitfalls.
    today = as_of.date()
    if as_of.time() < session_close:
        return today - timedelta(days=1)
    return today


def daily_effective_as_of(as_of: datetime, session_close: time) -> datetime:
    """``as_of`` clamped so a DAILY-timeframe repository read excludes
    today's not-yet-closed bar per :func:`daily_cutoff_date`.

    Concretely: the end of the cutoff date at ``session_close``, in the same
    tzinfo as ``as_of``. Never later than ``as_of`` itself.
    """
    cutoff = daily_cutoff_date(as_of, session_close)
    candidate = datetime.combine(cutoff, session_close, tzinfo=as_of.tzinfo)
    return min(candidate, as_of)


def candles_to_frame(candles) -> pd.DataFrame:
    """Convert an iterable of candle-like objects (``.timestamp/.open/...``)
    into a DataFrame indexed by timestamp, ascending.

    Duck-typed on purpose — accepts both ``mre.repository.Candle`` and any
    other object exposing the same attributes, without importing the
    repository module (see the import restriction in CLAUDE.md rule #5).
    """
    rows = [
        {
            "timestamp": c.timestamp,
            "open": c.open,
            "high": c.high,
            "low": c.low,
            "close": c.close,
            "volume": c.volume,
            "open_interest": c.open_interest,
        }
        for c in candles
    ]
    if not rows:
        return pd.DataFrame(
            columns=["open", "high", "low", "close", "volume", "open_interest"]
        )
    frame = pd.DataFrame(rows).set_index("timestamp").sort_index()
    return frame


__all__ = [
    "TF5_MINUTES",
    "TF15_MINUTES",
    "HOURLY_MINUTES",
    "resample_ohlcv",
    "daily_cutoff_date",
    "daily_effective_as_of",
    "candles_to_frame",
]
