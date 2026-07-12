"""Test-only builder for a synthetic ``option_history.db``.

Produces a small SQLite file matching the schema documented in
``option_history_database_interface.md`` §4.3 and §4.8. Only the columns MRE
M2 actually reads are populated; extra columns are left ``NULL`` or absent
because the real DB tolerates that too.

Covers the three index instruments the spec calls out plus VIX for the
future volatility-context path. All timestamps are IST (`+05:30`) to match
the real store.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

# Instrument identifiers live in tests only — CLAUDE.md rule #6 keeps them
# out of `src/mre/`. Consumers pass the strings back to the repository at
# call time.
NIFTY = "NIFTY"
BANKNIFTY = "BANKNIFTY"
SENSEX = "SENSEX"
VIX = "VIX"

ALL_INSTRUMENTS = (NIFTY, BANKNIFTY, SENSEX, VIX)

IST = ZoneInfo("Asia/Kolkata")
SESSION_OPEN = time(9, 15, tzinfo=IST)
SESSION_CLOSE = time(15, 30, tzinfo=IST)  # last bar starts at 15:29
BARS_PER_DAY = 375

# Instrument → (start_price, per-day drift)
_PRICE_SEED: dict[str, tuple[float, float]] = {
    NIFTY: (24000.0, 20.0),
    BANKNIFTY: (52000.0, 40.0),
    SENSEX: (79000.0, 60.0),
    VIX: (14.0, 0.1),
}


def build_fixture_db(
    path: Path,
    *,
    session_dates: Iterable[date],
    holidays: Iterable[date] = (),
    instruments: Iterable[str] = ALL_INSTRUMENTS,
    daily_only_dates: Iterable[date] = (),
) -> Path:
    """Create a small ``option_history.db`` at ``path``.

    ``session_dates`` lists every date to populate. Weekends are skipped.
    Dates in ``holidays`` are populated in ``daily_ranges`` but skipped in
    ``index_candles`` so tests can exercise the "no bars → holiday" branch.

    ``daily_only_dates`` adds extra ``daily_ranges`` rows only — no minute
    bars — for tests that need a long-enough daily history to clear MIE's
    ``short_series_daily`` (default 210) degradation guard without paying
    for a full minute-bar backfill over that whole range. Merged with
    ``session_dates`` in chronological order before generating prices, so
    the usual day-over-day drift stays monotonic across the combined range.
    """
    holidays_set = {d for d in holidays}
    dates = [d for d in session_dates if d.weekday() < 5]
    daily_only = [d for d in daily_only_dates if d.weekday() < 5]

    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    try:
        _create_schema(conn)
        _populate_minute_bars(conn, instruments, dates, holidays_set)
        _populate_daily_bars(conn, instruments, sorted(daily_only + dates))
        conn.commit()
    finally:
        conn.close()
    return path


# ---------------------------------------------------------------------------
# Schema + population helpers
# ---------------------------------------------------------------------------


def _create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE index_candles (
            symbol         TEXT NOT NULL,
            instrument_key TEXT,
            timestamp      TEXT NOT NULL,
            open           REAL,
            high           REAL,
            low            REAL,
            close          REAL,
            volume         INTEGER DEFAULT 0,
            open_interest  INTEGER DEFAULT 0,
            PRIMARY KEY (symbol, timestamp)
        );

        CREATE INDEX idx_index_candles_symbol
            ON index_candles(symbol, timestamp);

        CREATE TABLE daily_ranges (
            underlying      TEXT NOT NULL,
            trade_date      TEXT NOT NULL,
            open            REAL,
            high            REAL,
            low             REAL,
            close           REAL,
            minimum_strike  REAL,
            maximum_strike  REAL,
            created_at      TEXT,
            PRIMARY KEY (underlying, trade_date)
        );
        """
    )


def _populate_minute_bars(
    conn: sqlite3.Connection,
    instruments: Iterable[str],
    dates: list[date],
    holidays: set[date],
) -> None:
    """Populate 375 minute bars per instrument per non-holiday date."""
    rows: list[tuple] = []
    for instrument in instruments:
        base_price, drift = _PRICE_SEED[instrument]
        for day_ix, d in enumerate(dates):
            if d in holidays:
                continue
            open_price = base_price + day_ix * drift
            for bar in range(BARS_PER_DAY):
                ts = datetime.combine(d, SESSION_OPEN) + timedelta(minutes=bar)
                # Deterministic wiggle so each bar is unique but reproducible.
                wobble = ((bar % 20) - 10) * 0.05
                o = open_price + bar * 0.01 + wobble
                h = o + 0.20
                lo = o - 0.20
                c = o + 0.10
                rows.append(
                    (
                        instrument,
                        None,
                        ts.isoformat(),
                        o,
                        h,
                        lo,
                        c,
                        0,
                        0,
                    )
                )
    conn.executemany(
        "INSERT INTO index_candles "
        "(symbol, instrument_key, timestamp, open, high, low, close, volume, open_interest) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )


def _populate_daily_bars(
    conn: sqlite3.Connection,
    instruments: Iterable[str],
    dates: list[date],
) -> None:
    rows: list[tuple] = []
    for instrument in instruments:
        base_price, drift = _PRICE_SEED[instrument]
        for day_ix, d in enumerate(dates):
            open_price = base_price + day_ix * drift
            rows.append(
                (
                    instrument,
                    d.isoformat(),
                    open_price,
                    open_price + 30.0,
                    open_price - 20.0,
                    open_price + 15.0,
                    None,
                    None,
                    None,
                )
            )
    conn.executemany(
        "INSERT INTO daily_ranges "
        "(underlying, trade_date, open, high, low, close, minimum_strike, maximum_strike, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )


__all__ = [
    "build_fixture_db",
    "ALL_INSTRUMENTS",
    "NIFTY",
    "BANKNIFTY",
    "SENSEX",
    "VIX",
    "IST",
    "SESSION_OPEN",
    "SESSION_CLOSE",
    "BARS_PER_DAY",
]
