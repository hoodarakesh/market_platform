"""``generate_draft`` — orchestrates the heuristics into a draft
``GroundTruth`` (§Ground Truth Assistant).

Reads OHLC via the MRE ``HistoricalDataRepository`` Protocol and the raw
MRE indicator/resampling library — nothing from MIE, ever (CI grep guard
over this whole package). A pure function of its inputs: no wall clock, no
randomness, so the same repository content + config + assistant version
always produces a byte-identical draft.
"""

from __future__ import annotations

from datetime import date, datetime, time, tzinfo
from typing import TYPE_CHECKING

import pandas as pd
from mre.feature_builder.alignment import (
    TF5_MINUTES,
    TF15_MINUTES,
    candles_to_frame,
    daily_effective_as_of,
    resample_ohlcv,
)
from mre.feature_builder.indicators import adx, ema
from mre.repository.protocol import Timeframe
from platform_contracts.ground_truth import GroundTruth, MarketType

from .heuristics import (
    compute_breakout,
    compute_difficulty,
    compute_market_type,
    compute_orb_end,
    compute_orb_levels,
    compute_reversal,
    compute_trend_end,
    compute_trend_start,
)

if TYPE_CHECKING:
    from mre.repository.protocol import HistoricalDataRepository

    from ..config import AssistantConfig

_EMA_PERIODS = (9, 20, 50)
_ADX_PERIOD = 14


def generate_draft(
    *,
    instrument: str,
    session_date: date,
    session_open: time,
    session_close: time,
    expiry_weekday: str | None,
    session_tzinfo: tzinfo,
    repository: HistoricalDataRepository,
    config: AssistantConfig,
) -> GroundTruth:
    session_open_ts = datetime.combine(session_date, session_open, tzinfo=session_tzinfo)
    session_close_ts = datetime.combine(session_date, session_close, tzinfo=session_tzinfo)

    minute_candles = list(
        repository.iter_candles(
            instrument,
            Timeframe.MINUTE_1,
            start=session_open_ts,
            end=session_close_ts,
            as_of=session_close_ts,
        )
    )
    minute_frame = candles_to_frame(minute_candles)

    five_min = resample_ohlcv(minute_frame, TF5_MINUTES, session_open)
    tf15 = resample_ohlcv(minute_frame, TF15_MINUTES, session_open).copy()
    if tf15.empty:
        # mre's atr()/adx() index into row 0 unconditionally and raise on a
        # truly empty frame -- ema() alone is fine, but keep both paths
        # consistent rather than depending on that asymmetry.
        for period in _EMA_PERIODS:
            tf15[f"ema{period}"] = pd.Series(dtype=float, index=tf15.index)
        tf15["adx"] = pd.Series(dtype=float, index=tf15.index)
    else:
        for period in _EMA_PERIODS:
            tf15[f"ema{period}"] = ema(tf15["close"], period)
        tf15["adx"], _slope = adx(tf15["high"], tf15["low"], tf15["close"], _ADX_PERIOD)

    # --- ORB + breakout ---
    orb_end = compute_orb_end(session_open, config.orb.opening_range_minutes)
    orb_high, orb_low = compute_orb_levels(five_min, session_date, session_open, orb_end)
    if orb_high is not None:
        breakout_time, _breakout_side = compute_breakout(
            five_min,
            session_date,
            orb_end,
            orb_high,
            orb_low,
            confirmation_window_minutes=config.orb.confirmation_window_minutes,
            confirmation_candles=config.orb.confirmation_candles,
        )
    else:
        breakout_time = None

    # --- trend start / end / reversal ---
    trend_start_ts, trend_direction = compute_trend_start(
        tf15, adx_threshold=config.trend.adx_threshold
    )
    trend_end_ts = None
    reversal_ts = None
    trend_move_pct: float | None = None
    if trend_start_ts is not None:
        trend_end_ts = compute_trend_end(
            tf15, trend_start_ts, trend_direction, session_close_ts=session_close_ts
        )
        reversal_ts = compute_reversal(
            tf15, trend_end_ts, trend_direction, adx_threshold=config.trend.adx_threshold
        )
        open_at_start = float(tf15.loc[trend_start_ts, "open"])
        close_at_end = (
            float(tf15.loc[trend_end_ts, "close"])
            if trend_end_ts in tf15.index
            else float(tf15.iloc[-1]["close"])
        )
        if open_at_start:
            trend_move_pct = (close_at_end - open_at_start) / open_at_start * 100.0

    # --- gap / event / expiry ---
    gap_pct = _compute_gap_pct(
        repository, instrument, session_date, session_open, session_close, session_tzinfo
    )
    has_event = session_date.isoformat() in config.market_type.event_calendar.get(instrument, [])
    is_expiry_weekday = (
        expiry_weekday is not None
        and session_date.strftime("%A").upper() == expiry_weekday.upper()
    )

    market_type = compute_market_type(
        has_event=has_event,
        gap_pct=gap_pct,
        gap_threshold_pct=config.market_type.gap_threshold_pct,
        reversal=reversal_ts,
        trend_start=trend_start_ts,
        trend_move_pct=trend_move_pct,
        trend_move_threshold_pct=config.market_type.trend_move_threshold_pct,
        is_expiry_weekday=is_expiry_weekday,
    )

    actual_range_start = orb_end if market_type is MarketType.RANGE else None
    actual_range_end = session_close if market_type is MarketType.RANGE else None

    # --- difficulty ---
    if trend_start_ts is not None:
        if trend_end_ts in tf15.index:
            window_adx = tf15.loc[
                (tf15.index >= trend_start_ts) & (tf15.index <= trend_end_ts), "adx"
            ]
        else:
            window_adx = tf15.loc[tf15.index >= trend_start_ts, "adx"]
    else:
        window_adx = tf15["adx"]
    difficulty, max_adx = compute_difficulty(
        window_adx.dropna(),
        easy_adx_min=config.difficulty.easy_adx_min,
        medium_adx_min=config.difficulty.medium_adx_min,
        sustained_bars=config.difficulty.sustained_bars,
    )

    reasoning = _build_reasoning(
        gap_pct=gap_pct,
        trend_move_pct=trend_move_pct,
        has_event=has_event,
        is_expiry_weekday=is_expiry_weekday,
        max_adx=max_adx,
        sustained_bars=config.difficulty.sustained_bars,
        breakout_time=breakout_time,
        orb_high=orb_high,
        orb_low=orb_low,
        confirmation_candles=config.orb.confirmation_candles,
        confirmation_window_minutes=config.orb.confirmation_window_minutes,
        trend_start_ts=trend_start_ts,
        trend_direction=trend_direction,
        adx_threshold=config.trend.adx_threshold,
    )

    return GroundTruth(
        _status="draft_needs_review",
        _assistant_version=config.version,
        instrument=instrument,
        date=session_date,
        market_type=market_type,
        difficulty=difficulty,
        actual_open=session_open,
        actual_orb_end=orb_end,
        actual_breakout=breakout_time,
        actual_trend_start=trend_start_ts.time() if trend_start_ts is not None else None,
        actual_trend_end=trend_end_ts.time() if trend_end_ts is not None else None,
        actual_reversal=reversal_ts.time() if reversal_ts is not None else None,
        actual_range_start=actual_range_start,
        actual_range_end=actual_range_end,
        actual_close=session_close,
        notes=[],
        _reasoning=reasoning,
    )


def _compute_gap_pct(
    repository: HistoricalDataRepository,
    instrument: str,
    session_date: date,
    session_open: time,
    session_close: time,
    session_tzinfo: tzinfo,
) -> float:
    session_open_ts = datetime.combine(session_date, session_open, tzinfo=session_tzinfo)
    daily_as_of = daily_effective_as_of(session_open_ts, session_close)
    daily_bars = repository.get_candles(instrument, Timeframe.DAILY, as_of=daily_as_of, lookback=1)
    if not daily_bars:
        return 0.0
    prev_close = daily_bars[-1].close
    minute_bars = repository.get_candles(
        instrument, Timeframe.MINUTE_1, as_of=session_open_ts, lookback=1
    )
    if not minute_bars or not prev_close:
        return 0.0
    today_open = minute_bars[-1].open
    return (today_open - prev_close) / prev_close * 100.0


def _build_reasoning(
    *,
    gap_pct: float,
    trend_move_pct: float | None,
    has_event: bool,
    is_expiry_weekday: bool,
    max_adx: float,
    sustained_bars: int,
    breakout_time: time | None,
    orb_high: float | None,
    orb_low: float | None,
    confirmation_candles: int,
    confirmation_window_minutes: int,
    trend_start_ts,
    trend_direction: str | None,
    adx_threshold: float,
) -> dict[str, str]:
    move_str = f"{trend_move_pct:.2f}%" if trend_move_pct is not None else "n/a"
    reasoning = {
        "market_type": (
            f"gap_pct={gap_pct:.2f}%, trend_move_pct={move_str}, "
            f"has_event={has_event}, is_expiry_weekday={is_expiry_weekday}"
        ),
        "difficulty": f"max ADX sustained over {sustained_bars} consecutive tf15 bars = {max_adx:.1f}",
    }
    if breakout_time is not None and orb_high is not None and orb_low is not None:
        level = orb_high if trend_direction != "down" else orb_low
        reasoning["actual_breakout"] = (
            f"close crossed ORB level ({level:.2f}); confirmed by >= {confirmation_candles} "
            f"further closes within {confirmation_window_minutes} min"
        )
    if trend_start_ts is not None:
        order = "EMA9 > EMA20 > EMA50" if trend_direction == "up" else "EMA9 < EMA20 < EMA50"
        reasoning["actual_trend_start"] = (
            f"{order} first true at {trend_start_ts.time()} on tf15, ADX >= {adx_threshold}"
        )
    return reasoning


__all__ = ["generate_draft"]
