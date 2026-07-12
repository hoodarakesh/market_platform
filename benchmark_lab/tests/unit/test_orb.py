"""Hand-computed reference tests for ``heuristics/orb.py``."""

from __future__ import annotations

from datetime import date, time, timedelta, timezone

import pandas as pd

from benchmark_lab.ground_truth_assistant.heuristics.orb import (
    compute_breakout,
    compute_orb_end,
    compute_orb_levels,
)

IST = timezone(timedelta(hours=5, minutes=30))
SESSION_DATE = date(2026, 6, 17)
SESSION_OPEN = time(9, 15)


def _bars(rows: dict[str, tuple[float, float, float, float]]) -> pd.DataFrame:
    """``rows`` maps "HH:MM" -> (open, high, low, close)."""
    index = []
    data = []
    for hhmm, (o, h, low, c) in rows.items():
        h_, m_ = (int(x) for x in hhmm.split(":"))
        index.append(
            pd.Timestamp.combine(SESSION_DATE, time(h_, m_)).tz_localize(IST)
        )
        data.append({"open": o, "high": h, "low": low, "close": c})
    return pd.DataFrame(data, index=pd.DatetimeIndex(index, name="timestamp"))


def test_compute_orb_end() -> None:
    assert compute_orb_end(time(9, 15), 15) == time(9, 30)
    assert compute_orb_end(time(9, 15), 30) == time(9, 45)


def test_compute_orb_levels_uses_only_bars_in_window() -> None:
    bars = _bars(
        {
            "09:15": (100, 105, 99, 102),
            "09:20": (102, 108, 101, 104),
            "09:25": (104, 106, 100, 103),
            "09:30": (103, 999, 1, 103),  # in the *next* bucket -- excluded
        }
    )
    orb_high, orb_low = compute_orb_levels(bars, SESSION_DATE, SESSION_OPEN, time(9, 30))
    assert orb_high == 108
    assert orb_low == 99


def test_compute_orb_levels_empty_window_returns_none() -> None:
    bars = _bars({"09:30": (100, 101, 99, 100)})
    orb_high, orb_low = compute_orb_levels(bars, SESSION_DATE, SESSION_OPEN, time(9, 30))
    assert orb_high is None
    assert orb_low is None


def test_confirmed_up_breakout() -> None:
    bars = _bars(
        {
            "09:35": (108, 110, 107, 109),  # closes above orb_high=108 -> candidate
            "09:40": (109, 111, 108, 110),  # confirming #1
            "09:45": (110, 112, 109, 111),  # confirming #2
            "09:50": (111, 113, 110, 112),  # confirming #3
        }
    )
    breakout_time, side = compute_breakout(
        bars,
        SESSION_DATE,
        orb_end=time(9, 30),
        orb_high=108,
        orb_low=99,
        confirmation_window_minutes=20,
        confirmation_candles=3,
    )
    assert breakout_time == time(9, 35)
    assert side == "up"


def test_unconfirmed_breakout_is_skipped_for_later_confirmed_one() -> None:
    bars = _bars(
        {
            "09:35": (108, 110, 107, 109),  # false start -- closes above but no follow-through
            "09:40": (109, 109, 95, 96),  # reverses hard, closes back inside range
            "10:00": (100, 101, 99, 100),  # far later: a fresh down move begins
            "10:05": (100, 100, 90, 91),  # closes below orb_low=99 -> candidate
            "10:10": (91, 92, 88, 89),  # confirming #1
            "10:15": (89, 90, 85, 86),  # confirming #2
            "10:20": (86, 87, 80, 81),  # confirming #3
        }
    )
    breakout_time, side = compute_breakout(
        bars,
        SESSION_DATE,
        orb_end=time(9, 30),
        orb_high=108,
        orb_low=99,
        confirmation_window_minutes=20,
        confirmation_candles=3,
    )
    assert breakout_time == time(10, 5)
    assert side == "down"


def test_no_breakout_returns_none() -> None:
    bars = _bars({"09:35": (100, 101, 99, 100), "09:40": (100, 101, 99, 100)})
    breakout_time, side = compute_breakout(
        bars,
        SESSION_DATE,
        orb_end=time(9, 30),
        orb_high=108,
        orb_low=99,
        confirmation_window_minutes=20,
        confirmation_candles=3,
    )
    assert breakout_time is None
    assert side is None
