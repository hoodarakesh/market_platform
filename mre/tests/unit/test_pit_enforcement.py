"""M2 acceptance: point-in-time enforcement per instrument per timeframe.

The critical test injects a T+1 row into a **fresh writable** DB, points the
repository at it (read-only), queries with ``as_of = T``, and asserts the
T+1 row is invisible. Rebuilding without the T+1 row and repeating must
produce byte-identical results — that's the leakage-immutability property.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest

from mre.errors import PointInTimeViolationError
from mre.repository import (
    SqliteHistoricalRepository,
    Timeframe,
)
from mre.repository.point_in_time import (
    PIT_DAILY_CLAUSE,
    PIT_MINUTE_CLAUSE,
    iso_ist,
    verify_no_leakage,
)
from tests.fixtures.repository_db import (
    BANKNIFTY,
    IST,
    NIFTY,
    SENSEX,
    SESSION_OPEN,
    build_fixture_db,
)

# ---------------------------------------------------------------------------
# Core PIT behaviour
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("instrument", [NIFTY, BANKNIFTY, SENSEX])
@pytest.mark.parametrize("timeframe", list(Timeframe))
def test_iter_respects_as_of_per_instrument_per_timeframe(
    repo, instrument: str, timeframe: Timeframe
) -> None:
    """Nothing beyond ``as_of`` may come back for any (instrument, tf) pair."""
    day = date(2026, 1, 5)
    start = datetime.combine(day, SESSION_OPEN)
    if timeframe is Timeframe.DAILY:
        end = datetime(2026, 1, 9, 23, 59, tzinfo=IST)
        as_of = datetime(2026, 1, 6, 23, 59, tzinfo=IST)  # only Mon + Tue
    else:
        end = datetime.combine(day, time(15, 30, tzinfo=IST))
        as_of = datetime.combine(day, time(10, 0, tzinfo=IST))  # first 46 min

    got = list(
        repo.iter_candles(instrument, timeframe, start=start, end=end, as_of=as_of)
    )
    assert got, f"expected at least one bar for ({instrument}, {timeframe})"
    assert all(c.timestamp <= as_of for c in got)


def test_get_candles_respects_as_of(repo) -> None:
    as_of = datetime(2026, 1, 5, 9, 30, tzinfo=IST)
    candles = repo.get_candles(NIFTY, Timeframe.MINUTE_1, as_of=as_of, lookback=200)
    assert all(c.timestamp <= as_of for c in candles)


def test_naive_datetime_rejected_on_iter(repo) -> None:
    naive = datetime(2026, 1, 5, 10, 0)  # no tzinfo
    with pytest.raises(ValueError, match="timezone-aware"):
        list(
            repo.iter_candles(
                NIFTY,
                Timeframe.MINUTE_1,
                start=naive,
                end=naive,
                as_of=naive,
            )
        )


# ---------------------------------------------------------------------------
# Leakage: inject a T+1 row, assert it stays invisible
# ---------------------------------------------------------------------------


def _leakable_db(path: Path, session_dates, holidays=()) -> Path:
    """Build a fresh DB the caller can subsequently mutate (writable open)."""
    build_fixture_db(path, session_dates=session_dates, holidays=holidays)
    return path


def _inject_future_minute_row(db_path: Path, instrument: str, ts: datetime) -> None:
    """Insert a T+1 row into ``index_candles`` by opening WRITABLE.

    Simulates a leaky Feature Builder that pulled tomorrow's bar into the
    DB. The repository we test after this MUST NOT return that row when
    queried with ``as_of = T``.
    """
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO index_candles "
            "(symbol, instrument_key, timestamp, open, high, low, close, volume, open_interest) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (instrument, None, ts.isoformat(), 999.0, 999.0, 999.0, 999.0, 0, 0),
        )
        conn.commit()
    finally:
        conn.close()


def test_leakage_row_stays_invisible_via_iter(tmp_path: Path) -> None:
    db = _leakable_db(
        tmp_path / "leak.db",
        session_dates=[date(2026, 1, 5), date(2026, 1, 6)],
    )
    # T = end of Monday's session; T+1 row lives one minute later.
    T = datetime(2026, 1, 5, 15, 30, tzinfo=IST)  # noqa: N806 - PIT notation
    T_plus_1 = T + timedelta(minutes=1)  # noqa: N806 - PIT notation
    _inject_future_minute_row(db, NIFTY, T_plus_1)

    repo = SqliteHistoricalRepository(db)
    try:
        got = list(
            repo.iter_candles(
                NIFTY,
                Timeframe.MINUTE_1,
                start=datetime(2026, 1, 5, 9, 15, tzinfo=IST),
                end=T_plus_1 + timedelta(hours=1),
                as_of=T,
            )
        )
    finally:
        repo.close()

    assert all(c.timestamp <= T for c in got)
    assert not any(c.timestamp == T_plus_1 for c in got)


def test_leakage_row_stays_invisible_via_tail(tmp_path: Path) -> None:
    db = _leakable_db(tmp_path / "leak2.db", session_dates=[date(2026, 1, 5)])
    T = datetime(2026, 1, 5, 15, 29, tzinfo=IST)  # noqa: N806 - PIT notation
    T_plus_1 = T + timedelta(minutes=5)  # noqa: N806 - PIT notation
    _inject_future_minute_row(db, NIFTY, T_plus_1)

    repo = SqliteHistoricalRepository(db)
    try:
        got = repo.get_candles(NIFTY, Timeframe.MINUTE_1, as_of=T, lookback=1_000)
    finally:
        repo.close()

    assert got
    assert got[-1].timestamp <= T
    assert not any(c.timestamp == T_plus_1 for c in got)


def test_two_repos_before_and_after_leak_produce_identical_output(
    tmp_path: Path,
) -> None:
    """Injecting a T+1 row must not change what a ``as_of=T`` query returns."""
    clean = _leakable_db(tmp_path / "clean.db", session_dates=[date(2026, 1, 5)])
    leaky = _leakable_db(tmp_path / "leaky.db", session_dates=[date(2026, 1, 5)])
    T = datetime(2026, 1, 5, 15, 30, tzinfo=IST)  # noqa: N806 - PIT notation
    _inject_future_minute_row(leaky, NIFTY, T + timedelta(minutes=1))

    def _snapshot(db):
        repo = SqliteHistoricalRepository(db)
        try:
            return [
                (c.timestamp.isoformat(), c.open, c.high, c.low, c.close)
                for c in repo.iter_candles(
                    NIFTY,
                    Timeframe.MINUTE_1,
                    start=datetime(2026, 1, 5, 9, 15, tzinfo=IST),
                    end=T,
                    as_of=T,
                )
            ]
        finally:
            repo.close()

    assert _snapshot(clean) == _snapshot(leaky)


# ---------------------------------------------------------------------------
# PIT SQL discipline — every generated query names the shared clause
# ---------------------------------------------------------------------------


def test_pit_clauses_are_module_level_constants() -> None:
    """A hand-rolled query without the clause is easy to grep for."""
    assert "timestamp <= ?" in PIT_MINUTE_CLAUSE
    assert "trade_date <= ?" in PIT_DAILY_CLAUSE


def test_pit_sql_appears_in_generated_queries() -> None:
    """The SQLite backend must embed the PIT clause verbatim in every
    minute / daily read path so an audit can grep the source for
    forbidden bypasses."""
    from mre.repository import sqlite_repository as impl

    source = Path(impl.__file__).read_text()
    # Both clauses must appear inline in the SQL construction.
    assert PIT_MINUTE_CLAUSE in source
    assert PIT_DAILY_CLAUSE in source


def test_verify_no_leakage_catches_bypass_rows() -> None:
    as_of = datetime(2026, 1, 5, 10, 0, tzinfo=IST)
    good = [(iso_ist(as_of - timedelta(minutes=1)), 100.0)]
    bad = [(iso_ist(as_of + timedelta(minutes=1)), 999.0)]

    verify_no_leakage(good, as_of)  # no raise
    with pytest.raises(PointInTimeViolationError):
        verify_no_leakage(bad, as_of)
