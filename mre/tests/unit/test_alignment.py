"""M3 acceptance: alignment rules — session-anchored resampling and the
"today's daily bar excluded until close" point-in-time rule."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from mre.feature_builder.alignment import (
    daily_cutoff_date,
    daily_effective_as_of,
    resample_ohlcv,
)

IST = ZoneInfo("Asia/Kolkata")
SESSION_OPEN = time(9, 15)
SESSION_CLOSE = time(15, 30)


def _minute_frame(day: date, n_bars: int) -> pd.DataFrame:
    start = datetime.combine(day, SESSION_OPEN, tzinfo=IST)
    idx = [start + timedelta(minutes=i) for i in range(n_bars)]
    return pd.DataFrame(
        {
            "open": [100.0 + i * 0.1 for i in range(n_bars)],
            "high": [100.2 + i * 0.1 for i in range(n_bars)],
            "low": [99.8 + i * 0.1 for i in range(n_bars)],
            "close": [100.1 + i * 0.1 for i in range(n_bars)],
            "volume": [10] * n_bars,
            "open_interest": [0] * n_bars,
        },
        index=pd.DatetimeIndex(idx),
    )


# ---------------------------------------------------------------------------
# resample_ohlcv
# ---------------------------------------------------------------------------


def test_resample_buckets_are_session_anchored_not_clock_anchored() -> None:
    day = date(2026, 1, 5)
    frame = _minute_frame(day, 130)  # covers 09:15 -> 11:25
    hourly = resample_ohlcv(frame, 60, SESSION_OPEN)

    # First hourly bucket must start exactly at session open, not 09:00 or
    # 10:00 (a clock-anchored resample would produce those instead).
    first_bucket = hourly.index[0]
    assert first_bucket == datetime.combine(day, SESSION_OPEN, tzinfo=IST)
    # Second bucket starts exactly 60 minutes later.
    assert hourly.index[1] == first_bucket + timedelta(minutes=60)


def test_resample_ohlc_aggregation_correct() -> None:
    day = date(2026, 1, 5)
    frame = _minute_frame(day, 5)
    bucket = resample_ohlcv(frame, 5, SESSION_OPEN)
    row = bucket.iloc[0]
    assert row["open"] == frame["open"].iloc[0]
    assert row["close"] == frame["close"].iloc[-1]
    assert row["high"] == frame["high"].max()
    assert row["low"] == frame["low"].min()
    assert row["volume"] == frame["volume"].sum()


def test_resample_only_includes_buckets_with_data() -> None:
    day = date(2026, 1, 5)
    frame = _minute_frame(day, 5)  # < one full 15-min bucket
    bucket15 = resample_ohlcv(frame, 15, SESSION_OPEN)
    assert len(bucket15) == 1  # a single partial bucket, not padded


def test_resample_empty_frame_returns_empty() -> None:
    empty = pd.DataFrame(columns=["open", "high", "low", "close", "volume", "open_interest"])
    result = resample_ohlcv(empty, 15, SESSION_OPEN)
    assert result.empty


def test_resample_does_not_leak_into_earlier_buckets() -> None:
    """Appending bars for a brand-new, later bucket must not change any
    bucket that was already *complete* in the baseline — the resampler must
    never look ahead of a bucket's own time window.

    (30 bars = exactly two complete 15-minute buckets: [09:15,09:30) and
    [09:30,09:45). Extending to 45 bars adds a third bucket, [09:45,10:00);
    it must not touch the first two.)
    """
    day = date(2026, 1, 5)
    frame = _minute_frame(day, 30)
    baseline = resample_ohlcv(frame, 15, SESSION_OPEN)
    assert len(baseline) == 2  # sanity: both buckets complete, none partial

    frame_extended = _minute_frame(day, 45)
    extended = resample_ohlcv(frame_extended, 15, SESSION_OPEN)
    assert len(extended) == 3

    for ts in baseline.index:
        pd.testing.assert_series_equal(baseline.loc[ts], extended.loc[ts], check_names=False)


# ---------------------------------------------------------------------------
# daily cutoff rule
# ---------------------------------------------------------------------------


def test_daily_cutoff_before_close_excludes_today() -> None:
    as_of = datetime(2026, 1, 7, 11, 0, tzinfo=IST)  # mid-session
    assert daily_cutoff_date(as_of, SESSION_CLOSE) == date(2026, 1, 6)


def test_daily_cutoff_at_or_after_close_includes_today() -> None:
    as_of = datetime(2026, 1, 7, 15, 30, tzinfo=IST)
    assert daily_cutoff_date(as_of, SESSION_CLOSE) == date(2026, 1, 7)

    later = datetime(2026, 1, 7, 18, 0, tzinfo=IST)
    assert daily_cutoff_date(later, SESSION_CLOSE) == date(2026, 1, 7)


def test_daily_effective_as_of_never_exceeds_as_of() -> None:
    as_of = datetime(2026, 1, 7, 9, 20, tzinfo=IST)  # just after open
    effective = daily_effective_as_of(as_of, SESSION_CLOSE)
    assert effective <= as_of
    assert effective.date() == date(2026, 1, 6)


def test_daily_effective_as_of_after_close_uses_today() -> None:
    as_of = datetime(2026, 1, 7, 16, 0, tzinfo=IST)
    effective = daily_effective_as_of(as_of, SESSION_CLOSE)
    assert effective.date() == date(2026, 1, 7)
    assert effective.time() == SESSION_CLOSE
