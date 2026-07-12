"""End-to-end + determinism tests for
``ground_truth_assistant.assistant.generate_draft``."""

from __future__ import annotations

from datetime import date, time

from platform_contracts.ground_truth import Difficulty, GroundTruthStatus, MarketType

from benchmark_lab.config import AssistantConfig
from benchmark_lab.ground_truth_assistant.assistant import generate_draft
from tests.fixtures.candle_gen import (
    IST,
    build_flat_minute_candles,
    build_prior_day_daily_candle,
    build_trending_minute_candles,
)
from tests.fixtures.fake_repository import FakeRepository

INSTRUMENT = "fixture-symbol"
SESSION_DATE = date(2026, 6, 18)  # a Thursday
SESSION_OPEN = time(9, 15)
SESSION_CLOSE = time(15, 30)
PRIOR_DATE = date(2026, 6, 17)


def _repo(minute_candles, prior_close: float = 100.0) -> FakeRepository:
    daily = [build_prior_day_daily_candle(PRIOR_DATE, SESSION_CLOSE, prior_close)]
    return FakeRepository(
        minute_candles={INSTRUMENT: minute_candles}, daily_candles={INSTRUMENT: daily}
    )


def _generate(repo, config: AssistantConfig | None = None, **overrides):
    kwargs = dict(
        instrument=INSTRUMENT,
        session_date=SESSION_DATE,
        session_open=SESSION_OPEN,
        session_close=SESSION_CLOSE,
        expiry_weekday="THURSDAY",
        session_tzinfo=IST,
        repository=repo,
        config=config or AssistantConfig(),
    )
    kwargs.update(overrides)
    return generate_draft(**kwargs)


def test_strong_uptrend_session_classifies_trend_up_easy() -> None:
    candles = build_trending_minute_candles(SESSION_DATE, SESSION_OPEN, count=90, drift_per_min=0.8)
    gt = _generate(_repo(candles, prior_close=100.0))

    assert gt.status == GroundTruthStatus.DRAFT_NEEDS_REVIEW
    assert gt.market_type is MarketType.TREND_UP
    assert gt.difficulty is Difficulty.EASY
    assert gt.actual_trend_start is not None
    assert gt.reasoning is not None
    assert "market_type" in gt.reasoning
    assert "actual_trend_start" in gt.reasoning


def test_flat_session_classifies_range() -> None:
    candles = build_flat_minute_candles(SESSION_DATE, SESSION_OPEN, count=90, price=100.0)
    gt = _generate(_repo(candles, prior_close=100.0), expiry_weekday=None)

    assert gt.market_type is MarketType.RANGE
    assert gt.actual_range_start == gt.actual_orb_end
    assert gt.actual_range_end == gt.actual_close


def test_flat_session_on_expiry_weekday_classifies_expiry_drift() -> None:
    candles = build_flat_minute_candles(SESSION_DATE, SESSION_OPEN, count=90, price=100.0)
    gt = _generate(_repo(candles, prior_close=100.0), expiry_weekday="THURSDAY")

    assert gt.market_type is MarketType.EXPIRY_DRIFT


def test_event_calendar_overrides_everything() -> None:
    candles = build_trending_minute_candles(SESSION_DATE, SESSION_OPEN, count=90, drift_per_min=0.8)
    config = AssistantConfig()
    config.market_type.event_calendar[INSTRUMENT] = [SESSION_DATE.isoformat()]
    gt = _generate(_repo(candles, prior_close=100.0), config=config)

    assert gt.market_type is MarketType.EVENT


def test_gap_up_detected_from_prior_close() -> None:
    candles = build_flat_minute_candles(SESSION_DATE, SESSION_OPEN, count=90, price=110.0)
    # prior close 100 -> today's open ~110 -> gap ~10% >> default 0.5% threshold
    gt = _generate(_repo(candles, prior_close=100.0), expiry_weekday=None)

    assert gt.market_type is MarketType.GAP_UP


def test_actual_open_and_close_come_from_session_times() -> None:
    candles = build_flat_minute_candles(SESSION_DATE, SESSION_OPEN, count=90, price=100.0)
    gt = _generate(_repo(candles, prior_close=100.0))

    assert gt.actual_open == SESSION_OPEN
    assert gt.actual_close == SESSION_CLOSE
    assert gt.actual_orb_end == time(9, 30)


def test_assistant_is_deterministic() -> None:
    candles = build_trending_minute_candles(SESSION_DATE, SESSION_OPEN, count=90, drift_per_min=0.8)

    gt_a = _generate(_repo(candles, prior_close=100.0))
    gt_b = _generate(_repo(candles, prior_close=100.0))

    assert gt_a.model_dump(by_alias=True) == gt_b.model_dump(by_alias=True)
    assert gt_a.model_dump_json(by_alias=True) == gt_b.model_dump_json(by_alias=True)


def test_empty_session_degrades_gracefully_to_range() -> None:
    repo = FakeRepository(minute_candles={}, daily_candles={})
    gt = _generate(repo, expiry_weekday=None)

    assert gt.market_type is MarketType.RANGE
    assert gt.difficulty is Difficulty.HARD
    assert gt.actual_breakout is None
    assert gt.actual_trend_start is None
