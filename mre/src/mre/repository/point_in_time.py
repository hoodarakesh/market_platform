"""Point-in-time SQL fragments + a leakage validator.

The spec's non-negotiable: at ``as_of = T``, no row with ``timestamp > T``
may enter the store. Ever. This module concentrates the enforcement in one
place so the SQLite backend can reuse it, and so leakage tests can inject
a fake T+1 row and assert it never comes back.
"""

from __future__ import annotations

from datetime import datetime

from ..errors import PointInTimeViolationError

# Kept as constants (not f-strings) so the tests can grep for the exact
# ``timestamp <= ?`` fragment in the built SQL and catch anyone who bypasses
# it via a hand-rolled query.
PIT_MINUTE_CLAUSE = "timestamp <= ?"
PIT_DAILY_CLAUSE = "trade_date <= ?"


def iso_ist(ts: datetime) -> str:
    """Serialize a tz-aware datetime to the DB's ISO-8601 IST format.

    Callers pass tz-aware datetimes; the DB stores strings like
    ``2026-06-23T09:15:00+05:30``. If the caller passes a naive datetime we
    raise — silently coercing to UTC or local time would make PIT queries
    subtly wrong.
    """
    if ts.tzinfo is None:
        raise ValueError(
            "point-in-time queries require timezone-aware datetimes; "
            f"got naive {ts.isoformat()!r}"
        )
    return ts.isoformat()


def verify_no_leakage(rows: list[tuple], as_of: datetime, timestamp_col: int = 0) -> None:
    """Assert that every row's timestamp is ``<= as_of``.

    Belt-and-braces check for leakage tests. In production the DB layer
    enforces this via the ``PIT_*_CLAUSE`` predicate; this helper is used
    in tests to catch a hypothetical bypass. Row shape: the timestamp lives
    at ``rows[i][timestamp_col]`` as an ISO-8601 string.
    """
    boundary = iso_ist(as_of)
    for row in rows:
        raw = row[timestamp_col]
        if raw > boundary:
            raise PointInTimeViolationError(
                f"row {raw!r} > as_of {boundary!r} — server-side PIT filter "
                "was bypassed"
            )


__all__ = ["PIT_MINUTE_CLAUSE", "PIT_DAILY_CLAUSE", "iso_ist", "verify_no_leakage"]
