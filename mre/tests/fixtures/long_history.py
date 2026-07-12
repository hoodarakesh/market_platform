"""Shared long-history fixture DB builder (§22 M8/M9).

MIE degrades to UNKNOWN/confidence=0 whenever ``daily.close`` has fewer
than ``short_series_daily`` (default 210) bars of history, and
``hourly``/``tf15``/``tf5`` need real minute-bar history too since they're
resampled from actual candles rather than read from a separate table (see
``mie/validation.py`` and ``mre/feature_builder/builder.py``). MRE's
standard 5-day fixture DB is far too short for either — every snapshot
degrades regardless of MIE config, which silently defeats any test that
wants to see real regime/confidence behavior (comparisons, golden
fixtures, performance smoke). This builds a DB with a cheap daily-only
backfill (no minute bars) well past the 210-bar mark, plus real minute
bars only for the ~15 days the resampled intraday timeframes actually need.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from .repository_db import build_fixture_db

TEST_DATE = date(2026, 1, 8)

# hourly/tf15/tf5 are resampled from actual minute bars (not a separate
# table), so they need real minute-bar history too -- the builder's own
# comment puts hourly's ~60-bar threshold at ~10-11 trading days; 15 gives
# ~40% margin over that without paying for minute bars over the full daily
# backfill range (each extra day means another 375-row resample per candle).
MINUTE_HISTORY_DAYS = 15
DAILY_BACKFILL_DAYS = 230


def weekdays_before(end: date, count: int) -> list[date]:
    days: list[date] = []
    d = end - timedelta(days=1)
    while len(days) < count:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    return days


def build_long_history_db(path: Path, *, test_date: date = TEST_DATE) -> Path:
    """A fixture DB whose daily and hourly/tf15/tf5 history both clear
    MIE's ``short_series_*`` guards for ``test_date``. ``daily_ranges`` is
    backfilled cheaply (no minute bars) well past the 230-day mark; minute
    bars only go back the ~15 days the resampled intraday timeframes
    actually need.
    """
    minute_history_dates = [*weekdays_before(test_date, MINUTE_HISTORY_DAYS), test_date]
    daily_backfill_dates = weekdays_before(min(minute_history_dates), DAILY_BACKFILL_DAYS)
    return build_fixture_db(
        path,
        session_dates=minute_history_dates,
        daily_only_dates=daily_backfill_dates,
    )


__all__ = ["TEST_DATE", "build_long_history_db", "weekdays_before"]
