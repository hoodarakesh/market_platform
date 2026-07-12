"""Shared fixtures for the MIE test suite."""

from __future__ import annotations

from datetime import time
from pathlib import Path

import pytest

from mie.contracts import (
    AssetProfile,
    Direction,
    HoldingTime,
    MarketBias,
    MarketRegime,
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

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = REPO_ROOT / "config"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-goldens",
        action="store_true",
        default=False,
        help=(
            "Regenerate every golden MarketSnapshot fixture in tests/golden/ "
            "instead of comparing against them. Commit the resulting diff "
            "with a rationale in the commit message (§M7)."
        ),
    )


@pytest.fixture
def update_goldens(request: pytest.FixtureRequest) -> bool:
    return bool(request.config.getoption("--update-goldens"))


@pytest.fixture
def default_config_path() -> Path:
    return CONFIG_DIR / "mie_default.yaml"


@pytest.fixture
def nifty_asset_path() -> Path:
    return CONFIG_DIR / "assets" / "nifty.yaml"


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
def zero_risk() -> RiskRecommendation:
    return RiskRecommendation(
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


@pytest.fixture
def all_enum_values() -> dict[str, list[str]]:
    """Every enum value — used to check exhaustive round-trips."""
    return {
        "MarketBias": [e.value for e in MarketBias],
        "SessionPhase": [e.value for e in SessionPhase],
        "TrendStrength": [e.value for e in TrendStrength],
        "Volatility": [e.value for e in Volatility],
        "MarketStructure": [e.value for e in MarketStructure],
        "MarketRegime": [e.value for e in MarketRegime],
        "RegimeTransition": [e.value for e in RegimeTransition],
        "Direction": [e.value for e in Direction],
    }
