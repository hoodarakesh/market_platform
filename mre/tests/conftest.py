"""Shared fixtures for the MRE test suite."""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from pathlib import Path

import pytest
from mie.contracts import AssetProfile

from mre.contracts import ReplayConfig, ReplayMode

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = REPO_ROOT / "config"


@pytest.fixture
def default_config_path() -> Path:
    return CONFIG_DIR / "mre_default.yaml"


@pytest.fixture
def nifty_profile() -> AssetProfile:
    return AssetProfile(
        symbol="NIFTY",
        exchange="NSE",
        instrument_type="INDEX",
        lot_size=50,
        tick_size=0.05,
        currency="INR",
        session_open=time(9, 15),
        session_close=time(15, 30),
        pre_open_start=time(9, 0),
        expiry_weekday="THURSDAY",
        timezone="Asia/Kolkata",
    )


@pytest.fixture
def replay_config(nifty_profile) -> ReplayConfig:
    return ReplayConfig(
        replay_id="replay-1",
        session_id="test-session",
        instrument=nifty_profile.symbol,
        asset_profile=nifty_profile,
        session_date=date(2026, 1, 7),
        mode=ReplayMode.FULL_SESSION,
    )


@pytest.fixture
def utc_now() -> datetime:
    """A fixed UTC datetime for tests that need one — never the wall clock."""
    return datetime(2026, 1, 7, 4, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Repository (M2) — shared fixture DB used by every repository test.
# ---------------------------------------------------------------------------


# 5 weekdays starting Mon 2026-01-05; Wed 2026-01-07 is a synthetic holiday
# (skipped in index_candles, present in daily_ranges).
FIXTURE_SESSION_DATES = [
    date(2026, 1, 5),   # Mon
    date(2026, 1, 6),   # Tue
    date(2026, 1, 7),   # Wed
    date(2026, 1, 8),   # Thu
    date(2026, 1, 9),   # Fri
]
FIXTURE_HOLIDAYS = [date(2026, 1, 7)]


@pytest.fixture(scope="session")
def fixture_db_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build a synthetic ``option_history.db`` once per test session."""
    from tests.fixtures.repository_db import build_fixture_db

    path = tmp_path_factory.mktemp("repo") / "option_history.db"
    build_fixture_db(
        path,
        session_dates=FIXTURE_SESSION_DATES,
        holidays=FIXTURE_HOLIDAYS,
    )
    return path


@pytest.fixture
def repo(fixture_db_path):
    """Fresh repository against the shared fixture DB."""
    from mre.repository import SqliteHistoricalRepository

    r = SqliteHistoricalRepository(fixture_db_path)
    try:
        yield r
    finally:
        r.close()


# ---------------------------------------------------------------------------
# Long-history fixture DB (M8/M9) — clears MIE's short_series_* degradation
# guards so live-MIE tests see real regime/confidence behavior instead of
# UNKNOWN/confidence=0 everywhere. Built once per session since it's
# comparatively expensive (see tests/fixtures/long_history.py).
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def long_history_db_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    from tests.fixtures.long_history import build_long_history_db

    path = tmp_path_factory.mktemp("long_history_repo") / "option_history.db"
    return build_long_history_db(path)


@pytest.fixture
def long_history_repo(long_history_db_path):
    """Fresh repository against the shared long-history fixture DB."""
    from mre.repository import SqliteHistoricalRepository

    r = SqliteHistoricalRepository(long_history_db_path)
    try:
        yield r
    finally:
        r.close()


# ---------------------------------------------------------------------------
# Hand-built MarketSnapshot factory (M5) — summary/health/diff tests need
# small, fully-specified snapshots without a live MIE run.
# ---------------------------------------------------------------------------


@pytest.fixture
def make_snapshot(nifty_profile):
    """Factory: ``make_snapshot(timestamp=..., market_regime=..., ...)``.

    Every field has a tradeable-looking default so tests only need to
    override what the scenario actually cares about.
    """
    from mie.contracts import (
        Direction,
        HoldingTime,
        MarketBias,
        MarketRegime,
        MarketSnapshot,
        MarketStructure,
        PositionSize,
        RegimeTransition,
        RiskRecommendation,
        SessionPhase,
        StopLossType,
        TargetType,
        TrendStrength,
        Volatility,
    )

    def _make(
        *,
        snapshot_id: str = "snap-1",
        sequence: int = 0,
        session_id: str = "sess-1",
        timestamp: datetime = datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc),
        market_bias: MarketBias = MarketBias.BULLISH,
        session_phase: SessionPhase = SessionPhase.TREND_HOURS,
        market_regime: MarketRegime = MarketRegime.TREND_UP,
        previous_regime: MarketRegime | None = None,
        regime_transition: RegimeTransition = RegimeTransition.NONE,
        trend_strength: TrendStrength = TrendStrength.STRONG,
        volatility: Volatility = Volatility.NORMAL,
        market_structure: MarketStructure = MarketStructure.HH_HL,
        confidence: int = 70,
        market_quality: int = 65,
        trade_allowed: bool = True,
        recommended_direction: Direction = Direction.LONG_FAVOURABLE,
        recommended_strategies: list | None = None,
        reasons: list[str] | None = None,
        warnings: list[str] | None = None,
    ) -> MarketSnapshot:
        risk = (
            RiskRecommendation(
                position_size=PositionSize.FULL,
                position_size_fraction=1.0,
                risk_percent=1.0,
                holding_time=HoldingTime.INTRADAY,
                stop_loss_type=StopLossType.STRUCTURE_BASED,
                target_type=TargetType.TRAILING,
                max_trades_today=4,
                allow_reentry=True,
                allow_pyramiding=True,
                cooldown_minutes=15,
            )
            if trade_allowed
            else RiskRecommendation(
                position_size=PositionSize.ZERO,
                position_size_fraction=0.0,
                risk_percent=0.0,
                holding_time=HoldingTime.NONE,
                stop_loss_type=StopLossType.TIME_BASED,
                target_type=TargetType.FIXED_RR,
                max_trades_today=0,
                allow_reentry=False,
                allow_pyramiding=False,
                cooldown_minutes=60,
            )
        )
        return MarketSnapshot(
            snapshot_id=snapshot_id,
            sequence=sequence,
            session_id=session_id,
            timestamp=timestamp,
            asset=nifty_profile,
            market_bias=market_bias,
            session_phase=session_phase,
            market_regime=market_regime,
            previous_regime=previous_regime,
            regime_transition=regime_transition,
            trend_strength=trend_strength,
            volatility=volatility,
            market_structure=market_structure,
            confidence=confidence,
            market_quality=market_quality,
            trade_allowed=trade_allowed,
            recommended_direction=recommended_direction if trade_allowed else Direction.NONE,
            recommended_strategies=(
                (recommended_strategies or []) if trade_allowed else []
            ),
            risk=risk,
            reasons=reasons if reasons is not None else ["reason one", "reason two", "reason three"],
            warnings=warnings if warnings is not None else [],
        )

    return _make
