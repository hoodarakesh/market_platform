"""Small deterministic candle generators for benchmark_lab's own tests."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from mre.repository.protocol import Candle

IST = timezone(timedelta(hours=5, minutes=30))


def build_trending_minute_candles(
    session_date: date,
    session_open: time,
    *,
    count: int = 90,
    start_price: float = 100.0,
    drift_per_min: float = 0.5,
) -> list[Candle]:
    """A smooth, strongly-trending (high-ADX) uptrend session."""
    candles: list[Candle] = []
    ts = datetime.combine(session_date, session_open, tzinfo=IST)
    price = start_price
    for _ in range(count):
        o = price
        c = price + drift_per_min
        h = c + 0.1
        lo = o - 0.1
        candles.append(
            Candle(timestamp=ts, open=o, high=h, low=lo, close=c, volume=100, open_interest=0)
        )
        price = c
        ts += timedelta(minutes=1)
    return candles


def build_flat_minute_candles(
    session_date: date, session_open: time, *, count: int = 90, price: float = 100.0
) -> list[Candle]:
    """A featureless, low-ADX session -- classifies as RANGE."""
    candles: list[Candle] = []
    ts = datetime.combine(session_date, session_open, tzinfo=IST)
    for i in range(count):
        wobble = 0.05 if i % 2 == 0 else -0.05
        candles.append(
            Candle(
                timestamp=ts,
                open=price,
                high=price + abs(wobble) + 0.02,
                low=price - abs(wobble) - 0.02,
                close=price + wobble,
                volume=100,
                open_interest=0,
            )
        )
        ts += timedelta(minutes=1)
    return candles


def build_prior_day_daily_candle(prior_date: date, session_close: time, close_price: float) -> Candle:
    ts = datetime.combine(prior_date, session_close, tzinfo=IST)
    return Candle(
        timestamp=ts,
        open=close_price,
        high=close_price,
        low=close_price,
        close=close_price,
        volume=0,
        open_interest=0,
    )


__all__ = [
    "IST",
    "build_trending_minute_candles",
    "build_flat_minute_candles",
    "build_prior_day_daily_candle",
]
