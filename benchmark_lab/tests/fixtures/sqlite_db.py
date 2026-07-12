"""A minimal ``option_history.db``-shaped SQLite fixture for
benchmark_lab's own integration tests -- matches the schema
``mre.repository.SqliteHistoricalRepository`` expects (``index_candles`` /
``daily_ranges``). Small, standalone re-implementation rather than
importing MRE's test-only fixture module (which isn't part of the
installed ``mre`` package).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
SESSION_OPEN = time(9, 15)
BARS_PER_DAY = 375


def build_sqlite_fixture_db(
    path: Path,
    *,
    instrument: str,
    trading_days: Iterable[date],
    start_price: float = 100.0,
    drift_per_min: float = 0.3,
) -> Path:
    days = sorted(trading_days)
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            """
            CREATE TABLE index_candles (
                symbol TEXT NOT NULL, instrument_key TEXT, timestamp TEXT NOT NULL,
                open REAL, high REAL, low REAL, close REAL,
                volume INTEGER DEFAULT 0, open_interest INTEGER DEFAULT 0,
                PRIMARY KEY (symbol, timestamp)
            );
            CREATE INDEX idx_index_candles_symbol ON index_candles(symbol, timestamp);
            CREATE TABLE daily_ranges (
                underlying TEXT NOT NULL, trade_date TEXT NOT NULL,
                open REAL, high REAL, low REAL, close REAL,
                minimum_strike REAL, maximum_strike REAL, created_at TEXT,
                PRIMARY KEY (underlying, trade_date)
            );
            """
        )
        minute_rows = []
        daily_rows = []
        price = start_price
        for day_ix, d in enumerate(days):
            day_open_price = start_price + day_ix * (drift_per_min * BARS_PER_DAY)
            price = day_open_price
            ts = datetime.combine(d, SESSION_OPEN)
            for _ in range(BARS_PER_DAY):
                o = price
                c = price + drift_per_min
                minute_rows.append(
                    (
                        instrument,
                        None,
                        ts.replace(tzinfo=IST).isoformat(),
                        o,
                        c + 0.1,
                        o - 0.1,
                        c,
                        100,
                        0,
                    )
                )
                price = c
                ts += timedelta(minutes=1)
            daily_rows.append(
                (
                    instrument,
                    d.isoformat(),
                    day_open_price,
                    price + 0.2,
                    day_open_price - 0.2,
                    price,
                    None,
                    None,
                    None,
                )
            )
        conn.executemany(
            "INSERT INTO index_candles "
            "(symbol, instrument_key, timestamp, open, high, low, close, volume, open_interest) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            minute_rows,
        )
        conn.executemany(
            "INSERT INTO daily_ranges "
            "(underlying, trade_date, open, high, low, close, minimum_strike, maximum_strike, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            daily_rows,
        )
        conn.commit()
    finally:
        conn.close()
    return path


__all__ = ["build_sqlite_fixture_db", "IST", "SESSION_OPEN", "BARS_PER_DAY"]
