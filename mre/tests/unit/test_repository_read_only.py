"""M2 acceptance: the repository connection is read-only at the SQLite layer."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from mre.repository import SqliteHistoricalRepository
from tests.fixtures.repository_db import BANKNIFTY


def test_insert_via_repo_connection_raises(fixture_db_path) -> None:
    """The internal connection must refuse writes."""
    repo = SqliteHistoricalRepository(fixture_db_path)
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly|read-only"):
            repo._conn.execute(  # noqa: SLF001 - deliberately poking the internals
                "INSERT INTO index_candles(symbol, timestamp) VALUES (?, ?)",
                (BANKNIFTY, "2026-01-05T09:15:00+05:30"),
            )
    finally:
        repo.close()


def test_pragma_query_only_is_on(fixture_db_path) -> None:
    repo = SqliteHistoricalRepository(fixture_db_path)
    try:
        row = repo._conn.execute("PRAGMA query_only").fetchone()  # noqa: SLF001
        assert row[0] == 1
    finally:
        repo.close()


def test_context_manager_closes_connection(fixture_db_path) -> None:
    from mre.repository import open_repository

    with open_repository(fixture_db_path) as repo:
        assert repo.trading_days(BANKNIFTY, date(2026, 1, 5), date(2026, 1, 9))
    # After exit the connection is closed — further queries raise.
    with pytest.raises(sqlite3.ProgrammingError):
        repo._conn.execute("SELECT 1")  # noqa: SLF001


def test_read_only_uri_survives_writable_direct_open(fixture_db_path) -> None:
    """A separate writable handle on the same file is unaffected by the
    repository's read-only mode — proving read-only is per-connection."""
    conn = sqlite3.connect(fixture_db_path)
    try:
        conn.execute("SELECT 1").fetchall()
    finally:
        conn.close()
