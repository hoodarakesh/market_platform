"""SQLite ``HistoricalDataRepository`` implementation.

Reads the platform's 13 GB option-history database via the ``index_candles``
and ``daily_ranges`` tables described in
``../nifty_paper_trader/nifty_pe/option_history_database_interface.md``.

Two enforcement layers make writes structurally impossible:

1. **URI-level read-only:** ``sqlite3.connect("file:...?mode=ro", uri=True)``.
   Even a malicious INSERT round-trip fails at the SQLite layer.
2. **Session-level guard:** ``PRAGMA query_only = ON``. Applied to every
   connection so a caller who somehow rewires the URI still can't write.

PIT filtering is server-side on every query — the ``PIT_MINUTE_CLAUSE`` /
``PIT_DAILY_CLAUSE`` constants from ``point_in_time`` are used verbatim so a
grep test can confirm the fragment lands in every generated SQL string.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from .point_in_time import PIT_DAILY_CLAUSE, PIT_MINUTE_CLAUSE, iso_ist
from .protocol import Candle, HistoricalDataRepository, Timeframe

# Query performance pragmas recommended by the DB interface doc.
_PRAGMAS = (
    "PRAGMA query_only = ON",
    "PRAGMA temp_store = MEMORY",
    "PRAGMA cache_size = -262144",
)

_IST = ZoneInfo("Asia/Kolkata")

# Trading-day boundary in the source DB's IST timezone. A daily bar spans
# 09:15 → 15:29; we timestamp daily rows at 15:30 IST so PIT comparisons
# against intraday timestamps behave predictably.
_END_OF_TRADING_DAY = time(15, 30, tzinfo=_IST)


class SqliteHistoricalRepository(HistoricalDataRepository):
    """Concrete ``HistoricalDataRepository`` over a SQLite ``option_history.db``.

    Instances hold one connection each. The connection is opened read-only
    and lives for the lifetime of the repository; callers do not need to
    manage transactions.
    """

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = Path(db_path)
        if not self._db_path.exists():
            raise FileNotFoundError(f"repository DB not found: {self._db_path}")
        self._conn = _connect_ro(self._db_path)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def iter_candles(
        self,
        instrument: str,
        timeframe: Timeframe,
        start: datetime,
        end: datetime,
        as_of: datetime,
    ) -> Iterator[Candle]:
        if end < start:
            return
        if as_of < start:
            return
        clipped_end = min(end, as_of)
        if timeframe == Timeframe.MINUTE_1:
            yield from self._iter_minute(instrument, start, clipped_end, as_of)
        elif timeframe == Timeframe.DAILY:
            yield from self._iter_daily(instrument, start, clipped_end, as_of)
        else:  # pragma: no cover - enum guard
            raise ValueError(f"unsupported timeframe {timeframe}")

    def get_candles(
        self,
        instrument: str,
        timeframe: Timeframe,
        as_of: datetime,
        lookback: int,
    ) -> list[Candle]:
        if lookback <= 0:
            return []
        if timeframe == Timeframe.MINUTE_1:
            return self._tail_minute(instrument, as_of, lookback)
        if timeframe == Timeframe.DAILY:
            return self._tail_daily(instrument, as_of, lookback)
        raise ValueError(f"unsupported timeframe {timeframe}")  # pragma: no cover

    def get_candle_at(
        self,
        instrument: str,
        timeframe: Timeframe,
        timestamp: datetime,
    ) -> Candle | None:
        if timeframe == Timeframe.MINUTE_1:
            row = self._conn.execute(
                "SELECT timestamp, open, high, low, close, volume, open_interest "
                "FROM index_candles WHERE symbol = ? AND timestamp = ? LIMIT 1",
                (instrument, iso_ist(timestamp)),
            ).fetchone()
            return _row_to_candle(row) if row else None
        if timeframe == Timeframe.DAILY:
            row = self._conn.execute(
                "SELECT trade_date, open, high, low, close FROM daily_ranges "
                "WHERE underlying = ? AND trade_date = ? LIMIT 1",
                (instrument, timestamp.date().isoformat()),
            ).fetchone()
            return _daily_row_to_candle(row) if row else None
        raise ValueError(f"unsupported timeframe {timeframe}")  # pragma: no cover

    def is_holiday(self, instrument: str, on: date) -> bool:
        # Weekends are structural holidays; still probe candles so a partial
        # weekend session (rare) doesn't misclassify.
        row = self._conn.execute(
            "SELECT COUNT(*) FROM index_candles "
            "WHERE symbol = ? AND substr(timestamp, 1, 10) = ?",
            (instrument, on.isoformat()),
        ).fetchone()
        return row[0] == 0

    def trading_days(
        self,
        instrument: str,
        start: date,
        end: date,
    ) -> list[date]:
        if end < start:
            return []
        rows = self._conn.execute(
            "SELECT DISTINCT substr(timestamp, 1, 10) AS d "
            "FROM index_candles "
            "WHERE symbol = ? AND d >= ? AND d <= ? "
            "ORDER BY d",
            (instrument, start.isoformat(), end.isoformat()),
        ).fetchall()
        return [date.fromisoformat(r[0]) for r in rows]

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _iter_minute(
        self,
        instrument: str,
        start: datetime,
        end: datetime,
        as_of: datetime,
    ) -> Iterator[Candle]:
        # The generated SQL contains PIT_MINUTE_CLAUSE literally; the grep
        # guard in tests/unit/test_pit_sql_uses_clauses.py enforces that.
        sql = (
            "SELECT timestamp, open, high, low, close, volume, open_interest "
            "FROM index_candles "
            "WHERE symbol = ? AND timestamp >= ? AND timestamp <= ? "
            f"AND {PIT_MINUTE_CLAUSE} "
            "ORDER BY timestamp"
        )
        cursor = self._conn.execute(
            sql, (instrument, iso_ist(start), iso_ist(end), iso_ist(as_of))
        )
        for row in cursor:
            yield _row_to_candle(row)

    def _iter_daily(
        self,
        instrument: str,
        start: datetime,
        end: datetime,
        as_of: datetime,
    ) -> Iterator[Candle]:
        sql = (
            "SELECT trade_date, open, high, low, close FROM daily_ranges "
            "WHERE underlying = ? AND trade_date >= ? AND trade_date <= ? "
            f"AND {PIT_DAILY_CLAUSE} "
            "ORDER BY trade_date"
        )
        cursor = self._conn.execute(
            sql,
            (
                instrument,
                start.date().isoformat(),
                end.date().isoformat(),
                as_of.date().isoformat(),
            ),
        )
        for row in cursor:
            yield _daily_row_to_candle(row)

    def _tail_minute(
        self, instrument: str, as_of: datetime, lookback: int
    ) -> list[Candle]:
        sql = (
            "SELECT timestamp, open, high, low, close, volume, open_interest "
            "FROM index_candles "
            f"WHERE symbol = ? AND {PIT_MINUTE_CLAUSE} "
            "ORDER BY timestamp DESC LIMIT ?"
        )
        rows = self._conn.execute(
            sql, (instrument, iso_ist(as_of), lookback)
        ).fetchall()
        return [_row_to_candle(r) for r in reversed(rows)]

    def _tail_daily(
        self, instrument: str, as_of: datetime, lookback: int
    ) -> list[Candle]:
        sql = (
            "SELECT trade_date, open, high, low, close FROM daily_ranges "
            f"WHERE underlying = ? AND {PIT_DAILY_CLAUSE} "
            "ORDER BY trade_date DESC LIMIT ?"
        )
        rows = self._conn.execute(
            sql, (instrument, as_of.date().isoformat(), lookback)
        ).fetchall()
        return [_daily_row_to_candle(r) for r in reversed(rows)]


# ---------------------------------------------------------------------------
# Connection factory
# ---------------------------------------------------------------------------


def _connect_ro(db_path: Path) -> sqlite3.Connection:
    """Open the DB read-only with performance pragmas applied."""
    uri = f"file:{db_path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, isolation_level=None)
    for pragma in _PRAGMAS:
        conn.execute(pragma)
    return conn


@contextmanager
def open_repository(db_path: str | Path) -> Iterator[SqliteHistoricalRepository]:
    """Context-manager helper that closes the underlying connection cleanly."""
    repo = SqliteHistoricalRepository(db_path)
    try:
        yield repo
    finally:
        repo.close()


# ---------------------------------------------------------------------------
# Row mappers
# ---------------------------------------------------------------------------


def _row_to_candle(row) -> Candle:
    ts_str, open_, high, low, close, volume, oi = row
    return Candle(
        timestamp=datetime.fromisoformat(ts_str),
        open=float(open_),
        high=float(high),
        low=float(low),
        close=float(close),
        volume=int(volume or 0),
        open_interest=int(oi or 0),
    )


def _daily_row_to_candle(row) -> Candle:
    trade_date, open_, high, low, close = row
    # Daily bars sit at the close of the trading day so PIT comparisons
    # against intraday timestamps behave predictably.
    ts = datetime.combine(date.fromisoformat(trade_date), _END_OF_TRADING_DAY)
    # daily_ranges has no volume / OI, indices don't either — always 0.
    return Candle(
        timestamp=ts,
        open=float(open_),
        high=float(high),
        low=float(low),
        close=float(close),
        volume=0,
        open_interest=0,
    )


__all__ = ["SqliteHistoricalRepository", "open_repository"]
