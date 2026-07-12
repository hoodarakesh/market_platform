"""M0 acceptance: snapshot_to_features emits exactly the documented keys (§10)."""

from __future__ import annotations

from datetime import datetime, timezone

from mie import snapshot_to_features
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

EXPECTED_KEYS = {
    "market.bias",
    "market.session_phase",
    "market.regime",
    "market.previous_regime",
    "market.regime_transition",
    "market.trend_strength",
    "market.volatility",
    "market.structure",
    "market.confidence",
    "market.quality",
    "market.trade_allowed",
    "market.direction",
}


def _snap(profile, *, previous: MarketRegime | None) -> MarketSnapshot:
    return MarketSnapshot(
        snapshot_id="s",
        sequence=0,
        session_id="x",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        asset=profile,
        market_bias=MarketBias.BULLISH,
        session_phase=SessionPhase.TREND_HOURS,
        market_regime=MarketRegime.TREND_UP,
        previous_regime=previous,
        regime_transition=RegimeTransition.NONE,
        trend_strength=TrendStrength.STRONG,
        volatility=Volatility.NORMAL,
        market_structure=MarketStructure.HH_HL,
        confidence=60,
        market_quality=55,
        trade_allowed=True,
        recommended_direction=Direction.LONG_FAVOURABLE,
        recommended_strategies=[],
        risk=RiskRecommendation(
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
        ),
        reasons=["a", "b", "c"],
        warnings=[],
    )


def test_keys_match_spec_exactly(nifty_profile) -> None:
    out = snapshot_to_features(_snap(nifty_profile, previous=MarketRegime.RANGE))
    assert set(out.keys()) == EXPECTED_KEYS


def test_previous_regime_none_serializes_as_none(nifty_profile) -> None:
    out = snapshot_to_features(_snap(nifty_profile, previous=None))
    assert out["market.previous_regime"] is None


def test_values_are_primitives(nifty_profile) -> None:
    out = snapshot_to_features(_snap(nifty_profile, previous=MarketRegime.RANGE))
    for k, v in out.items():
        assert isinstance(v, (str, int, bool, type(None))), (k, type(v))
