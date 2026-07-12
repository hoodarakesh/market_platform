"""A small in-memory ``HistoricalDataRepository`` fake for benchmark_lab's
own tests -- decoupled from MRE's SQLite fixture builder so these tests
stay fast and the input data stays easy to reason about by hand.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime

from mre.repository.protocol import Candle, Timeframe


class FakeRepository:
    def __init__(
        self,
        minute_candles: dict[str, list[Candle]] | None = None,
        daily_candles: dict[str, list[Candle]] | None = None,
    ) -> None:
        self._minute = minute_candles or {}
        self._daily = daily_candles or {}

    def _series(self, instrument: str, timeframe: Timeframe) -> list[Candle]:
        source = self._daily if timeframe == Timeframe.DAILY else self._minute
        return source.get(instrument, [])

    def iter_candles(
        self,
        instrument: str,
        timeframe: Timeframe,
        start: datetime,
        end: datetime,
        as_of: datetime,
    ) -> Iterator[Candle]:
        for c in self._series(instrument, timeframe):
            if start <= c.timestamp <= end and c.timestamp <= as_of:
                yield c

    def get_candles(
        self, instrument: str, timeframe: Timeframe, as_of: datetime, lookback: int
    ) -> list[Candle]:
        matching = [c for c in self._series(instrument, timeframe) if c.timestamp <= as_of]
        return matching[-lookback:] if lookback > 0 else []

    def get_candle_at(
        self, instrument: str, timeframe: Timeframe, timestamp: datetime
    ) -> Candle | None:
        for c in self._series(instrument, timeframe):
            if c.timestamp == timestamp:
                return c
        return None

    def is_holiday(self, instrument: str, on: date) -> bool:
        return not any(c.timestamp.date() == on for c in self._series(instrument, Timeframe.MINUTE_1))

    def trading_days(self, instrument: str, start: date, end: date) -> list[date]:
        days = {
            c.timestamp.date()
            for c in self._series(instrument, Timeframe.MINUTE_1)
            if start <= c.timestamp.date() <= end
        }
        return sorted(days)


__all__ = ["FakeRepository"]
