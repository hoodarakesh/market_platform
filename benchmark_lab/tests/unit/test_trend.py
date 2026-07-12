"""Hand-computed reference tests for ``heuristics/trend.py``."""

from __future__ import annotations

from datetime import date, time, timedelta, timezone

import pandas as pd

from benchmark_lab.ground_truth_assistant.heuristics.trend import (
    compute_reversal,
    compute_trend_end,
    compute_trend_start,
)

IST = timezone(timedelta(hours=5, minutes=30))
SESSION_DATE = date(2026, 6, 17)


def _tf15(rows: dict[str, tuple[float, float, float, float]]) -> pd.DataFrame:
    """``rows`` maps "HH:MM" -> (ema9, ema20, ema50, adx)."""
    index = []
    data = []
    for hhmm, (e9, e20, e50, adx_val) in rows.items():
        h_, m_ = (int(x) for x in hhmm.split(":"))
        index.append(pd.Timestamp.combine(SESSION_DATE, time(h_, m_)).tz_localize(IST))
        data.append({"ema9": e9, "ema20": e20, "ema50": e50, "adx": adx_val})
    return pd.DataFrame(data, index=pd.DatetimeIndex(index, name="timestamp"))


def _ts(hhmm: str) -> pd.Timestamp:
    h_, m_ = (int(x) for x in hhmm.split(":"))
    return pd.Timestamp.combine(SESSION_DATE, time(h_, m_)).tz_localize(IST)


def test_trend_start_requires_two_consecutive_bars() -> None:
    tf15 = _tf15(
        {
            "09:15": (105, 100, 95, 25),  # up condition true (single bar, no follow-through)
            "09:30": (100, 101, 95, 25),  # ema9 < ema20 -> condition breaks
            "09:45": (106, 101, 96, 26),  # up condition true, and...
            "10:00": (107, 102, 97, 27),  # ...true again -> qualifies as trend_start
        }
    )
    start, direction = compute_trend_start(tf15, adx_threshold=20.0)
    assert start == _ts("09:45")
    assert direction == "up"


def test_trend_start_requires_adx_threshold() -> None:
    tf15 = _tf15(
        {
            "09:15": (105, 100, 95, 10),  # EMA order right but ADX too low
            "09:30": (106, 101, 96, 12),
        }
    )
    start, direction = compute_trend_start(tf15, adx_threshold=20.0)
    assert start is None
    assert direction is None


def test_trend_start_detects_down_direction() -> None:
    tf15 = _tf15(
        {
            "09:15": (95, 100, 105, 22),  # ema9 < ema20 < ema50, ADX ok
            "09:30": (94, 99, 104, 23),
        }
    )
    start, direction = compute_trend_start(tf15, adx_threshold=20.0)
    assert start == _ts("09:15")
    assert direction == "down"


def test_trend_start_none_when_never_two_consecutive() -> None:
    tf15 = _tf15(
        {
            "09:15": (105, 100, 95, 25),
            "09:30": (100, 105, 95, 25),  # breaks the ordering
            "09:45": (106, 101, 96, 26),
            "10:00": (101, 106, 96, 26),  # breaks again
        }
    )
    start, direction = compute_trend_start(tf15, adx_threshold=20.0)
    assert start is None
    assert direction is None


def test_trend_end_crosses_back() -> None:
    tf15 = _tf15(
        {
            "09:45": (106, 101, 96, 26),
            "10:00": (107, 102, 97, 27),
            "10:15": (100, 107, 98, 20),  # ema9 < ema20 -> crosses back
        }
    )
    end = compute_trend_end(
        tf15, _ts("09:45"), "up", session_close_ts=_ts("15:30")
    )
    assert end == _ts("10:15")


def test_trend_end_falls_back_to_session_close() -> None:
    tf15 = _tf15(
        {
            "09:45": (106, 101, 96, 26),
            "10:00": (107, 102, 97, 27),
        }
    )
    end = compute_trend_end(
        tf15, _ts("09:45"), "up", session_close_ts=_ts("15:30")
    )
    assert end == _ts("15:30")


def test_reversal_detects_opposite_trend_after_trend_end() -> None:
    tf15 = _tf15(
        {
            "09:45": (106, 101, 96, 26),  # up trend
            "10:00": (107, 102, 97, 27),
            "10:15": (95, 100, 105, 22),  # trend_end (ema9<ema20) + start of down trend
            "10:30": (94, 99, 104, 23),  # confirms down trend -> reversal
        }
    )
    reversal = compute_reversal(tf15, _ts("10:15"), "up", adx_threshold=20.0)
    assert reversal == _ts("10:15")


def test_reversal_none_when_no_opposite_trend() -> None:
    tf15 = _tf15(
        {
            "09:45": (106, 101, 96, 26),
            "10:00": (107, 102, 97, 27),
            "10:15": (108, 107, 98, 20),  # trend ends but no opposite trend follows
        }
    )
    reversal = compute_reversal(tf15, _ts("10:15"), "up", adx_threshold=20.0)
    assert reversal is None
