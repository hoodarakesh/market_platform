"""``HistoricalDataRepository`` Protocol + supporting types (§5).

Only the shape lives here. The SQLite implementation lands in
``sqlite_repository.py``. Rules:

- Every read method takes ``as_of`` explicitly. No exceptions. No default.
  This makes it impossible to accidentally query "the latest value" — the
  caller states the temporal cursor and the implementation enforces
  ``timestamp <= as_of`` server-side.
- Timestamps are timezone-aware ``datetime`` values. The SQLite backend
  stores them as ISO-8601 strings with ``+05:30`` (Indian market time);
  callers pass tz-aware datetimes and the backend serializes them.
- ``iter_candles`` is a generator so multi-day / continuous-mode reads
  don't materialize huge lists.
- ``Instrument`` identity comes from the caller as a plain ``str``. No
  asset-name literals live in ``src/`` (CLAUDE.md rule #6).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime
from enum import Enum
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


class Timeframe(str, Enum):
    """Candle aggregation levels the repository can serve directly.

    Higher timeframes (5m / 15m / 1h) are derived by the Feature Builder
    from ``MINUTE_1``; the repository does not resample.
    """

    MINUTE_1 = "MINUTE_1"
    DAILY = "DAILY"


class Candle(BaseModel):
    """One OHLCV+OI bar. Frozen so callers can't mutate cached rows."""

    model_config = ConfigDict(frozen=True)

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int = Field(ge=0)
    open_interest: int = Field(ge=0)


@runtime_checkable
class HistoricalDataRepository(Protocol):
    """Read-only, point-in-time-safe candle store."""

    def iter_candles(
        self,
        instrument: str,
        timeframe: Timeframe,
        start: datetime,
        end: datetime,
        as_of: datetime,
    ) -> Iterator[Candle]:
        """Stream candles for ``instrument`` in ``[start, end]``.

        ``as_of`` clips the stream server-side: no row with ``timestamp >
        as_of`` may ever appear. Callers who forget to pass ``as_of``
        won't compile — it's required, not defaulted.
        """
        ...

    def get_candles(
        self,
        instrument: str,
        timeframe: Timeframe,
        as_of: datetime,
        lookback: int,
    ) -> list[Candle]:
        """The most-recent ``lookback`` candles with ``timestamp <= as_of``.

        Returned in ascending timestamp order. If fewer than ``lookback``
        rows exist, returns what's available (never pads).
        """
        ...

    def get_candle_at(
        self,
        instrument: str,
        timeframe: Timeframe,
        timestamp: datetime,
    ) -> Candle | None:
        """The candle whose stored timestamp exactly matches ``timestamp``.

        There's no ``as_of`` here because the caller is asking for a
        specific bar, and a candle at ``timestamp`` cannot leak future
        data by definition. Returns ``None`` when the bar doesn't exist.
        """
        ...

    def is_holiday(self, instrument: str, on: date) -> bool:
        """True when ``on`` is a weekend or has zero candles for ``instrument``.

        The SQLite backend implements this via a `count(*) == 0` probe over
        ``index_candles`` for the given date. Bespoke calendars can be
        layered on top by wrapping the repository.
        """
        ...

    def trading_days(
        self,
        instrument: str,
        start: date,
        end: date,
    ) -> list[date]:
        """Trading dates in ``[start, end]`` (inclusive) that have candles."""
        ...


__all__ = ["HistoricalDataRepository", "Timeframe", "Candle"]
