"""M2 acceptance: holiday support and trading_days enumeration."""

from __future__ import annotations

from datetime import date

import pytest

from tests.fixtures.repository_db import ALL_INSTRUMENTS, NIFTY


@pytest.mark.parametrize("instrument", ALL_INSTRUMENTS)
def test_weekend_is_holiday(repo, instrument: str) -> None:
    assert repo.is_holiday(instrument, date(2026, 1, 10))  # Sat
    assert repo.is_holiday(instrument, date(2026, 1, 11))  # Sun


@pytest.mark.parametrize("instrument", ALL_INSTRUMENTS)
def test_synthetic_holiday_flagged(repo, instrument: str) -> None:
    # 2026-01-07 has no index_candles in our fixture, so it's a holiday.
    assert repo.is_holiday(instrument, date(2026, 1, 7))


@pytest.mark.parametrize("instrument", ALL_INSTRUMENTS)
def test_open_session_not_holiday(repo, instrument: str) -> None:
    assert not repo.is_holiday(instrument, date(2026, 1, 5))
    assert not repo.is_holiday(instrument, date(2026, 1, 6))


def test_trading_days_skips_the_holiday(repo) -> None:
    days = repo.trading_days(NIFTY, date(2026, 1, 5), date(2026, 1, 9))
    assert days == [date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 8), date(2026, 1, 9)]


def test_trading_days_end_before_start_empty(repo) -> None:
    assert repo.trading_days(NIFTY, date(2026, 1, 9), date(2026, 1, 5)) == []


def test_trading_days_outside_populated_range_empty(repo) -> None:
    assert repo.trading_days(NIFTY, date(2020, 1, 1), date(2020, 1, 31)) == []
