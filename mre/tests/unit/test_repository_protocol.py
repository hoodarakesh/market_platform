"""M2 acceptance: the SQLite backend satisfies the Protocol shape and the
basic candle-serving contract per instrument per timeframe."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from mre.repository import (
    Candle,
    HistoricalDataRepository,
    SqliteHistoricalRepository,
    Timeframe,
)
from tests.fixtures.repository_db import (
    ALL_INSTRUMENTS,
    BARS_PER_DAY,
    IST,
    NIFTY,
    SESSION_CLOSE,
    SESSION_OPEN,
    VIX,
)


def test_backend_is_a_repository(repo: SqliteHistoricalRepository) -> None:
    """Structural conformance — the concrete class satisfies the Protocol."""
    assert isinstance(repo, HistoricalDataRepository)


def test_missing_db_raises(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        SqliteHistoricalRepository(tmp_path / "nope.db")


@pytest.mark.parametrize("instrument", ALL_INSTRUMENTS)
def test_iter_minute_returns_bars_for_open_session(repo, instrument: str) -> None:
    day = date(2026, 1, 5)  # Monday, not a holiday
    start = datetime.combine(day, SESSION_OPEN)
    end = datetime.combine(day, time(15, 30, tzinfo=IST))
    candles = list(
        repo.iter_candles(
            instrument,
            Timeframe.MINUTE_1,
            start=start,
            end=end,
            as_of=end,
        )
    )
    assert len(candles) == BARS_PER_DAY
    assert all(isinstance(c, Candle) for c in candles)
    # Timestamps strictly increasing.
    for prev, nxt in zip(candles, candles[1:], strict=False):
        assert nxt.timestamp > prev.timestamp


@pytest.mark.parametrize("instrument", ALL_INSTRUMENTS)
def test_iter_minute_holiday_returns_no_bars(repo, instrument: str) -> None:
    day = date(2026, 1, 7)  # synthetic holiday
    start = datetime.combine(day, SESSION_OPEN)
    end = datetime.combine(day, SESSION_CLOSE)
    candles = list(
        repo.iter_candles(
            instrument, Timeframe.MINUTE_1, start=start, end=end, as_of=end
        )
    )
    assert candles == []


@pytest.mark.parametrize("instrument", ALL_INSTRUMENTS)
def test_iter_daily_returns_one_bar_per_session_date(repo, instrument: str) -> None:
    start = datetime(2026, 1, 5, tzinfo=IST)
    end = datetime(2026, 1, 9, 23, 59, tzinfo=IST)
    candles = list(
        repo.iter_candles(
            instrument, Timeframe.DAILY, start=start, end=end, as_of=end
        )
    )
    # 5 weekdays populated in daily_ranges (holidays still get a daily row).
    assert len(candles) == 5


def test_get_candles_returns_tail(repo) -> None:
    day = date(2026, 1, 5)
    as_of = datetime.combine(day, time(9, 30, tzinfo=IST))  # first 15 min
    candles = repo.get_candles(NIFTY, Timeframe.MINUTE_1, as_of=as_of, lookback=10)
    assert len(candles) == 10
    # Ascending order — last is the most recent, at as_of.
    assert candles[-1].timestamp == as_of
    for prev, nxt in zip(candles, candles[1:], strict=False):
        assert nxt.timestamp > prev.timestamp


def test_get_candles_lookback_larger_than_available(repo) -> None:
    day = date(2026, 1, 5)
    as_of = datetime.combine(day, time(9, 20, tzinfo=IST))  # 6 bars into session
    candles = repo.get_candles(NIFTY, Timeframe.MINUTE_1, as_of=as_of, lookback=1_000)
    assert 1 <= len(candles) <= 6


def test_get_candles_zero_lookback_returns_empty(repo) -> None:
    as_of = datetime(2026, 1, 5, 10, 0, tzinfo=IST)
    assert repo.get_candles(NIFTY, Timeframe.MINUTE_1, as_of=as_of, lookback=0) == []


def test_get_candle_at_hit_and_miss(repo) -> None:
    ts = datetime(2026, 1, 5, 9, 15, tzinfo=IST)
    got = repo.get_candle_at(NIFTY, Timeframe.MINUTE_1, ts)
    assert got is not None
    assert got.timestamp == ts

    miss = datetime(2026, 1, 5, 9, 16, 30, tzinfo=IST)  # between bars
    assert repo.get_candle_at(NIFTY, Timeframe.MINUTE_1, miss) is None


def test_get_candle_at_daily_hit_and_miss(repo) -> None:
    ts = datetime(2026, 1, 5, 15, 30, tzinfo=IST)
    got = repo.get_candle_at(NIFTY, Timeframe.DAILY, ts)
    assert got is not None
    assert got.timestamp.date() == date(2026, 1, 5)

    # Weekend — no daily bar.
    assert (
        repo.get_candle_at(NIFTY, Timeframe.DAILY, datetime(2026, 1, 10, tzinfo=IST))
        is None
    )


def test_iter_candles_empty_when_end_before_start(repo) -> None:
    start = datetime(2026, 1, 8, tzinfo=IST)
    end = datetime(2026, 1, 6, tzinfo=IST)
    candles = list(
        repo.iter_candles(NIFTY, Timeframe.MINUTE_1, start=start, end=end, as_of=end)
    )
    assert candles == []


def test_iter_candles_empty_when_as_of_before_start(repo) -> None:
    start = datetime(2026, 1, 8, 9, 15, tzinfo=IST)
    end = datetime(2026, 1, 8, 15, 30, tzinfo=IST)
    as_of = datetime(2026, 1, 5, 12, 0, tzinfo=IST)
    candles = list(
        repo.iter_candles(NIFTY, Timeframe.MINUTE_1, start=start, end=end, as_of=as_of)
    )
    assert candles == []


def test_vix_is_a_first_class_symbol(repo) -> None:
    """Volatility context uses the same shape as the price indices."""
    day = date(2026, 1, 5)
    start = datetime.combine(day, SESSION_OPEN)
    end = start + timedelta(minutes=5)
    candles = list(
        repo.iter_candles(VIX, Timeframe.MINUTE_1, start=start, end=end, as_of=end)
    )
    assert len(candles) == 6  # 09:15..09:20 inclusive
