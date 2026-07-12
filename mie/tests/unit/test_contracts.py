"""M0 acceptance: enums cover the spec and all contract models round-trip JSON."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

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
    StrategyScore,
    TargetType,
    TrendStrength,
    Volatility,
)

# ---- enum coverage ---------------------------------------------------------


def test_market_bias_values():
    assert {e.value for e in MarketBias} == {"BULLISH", "BEARISH", "NEUTRAL"}


def test_session_phase_values():
    assert {e.value for e in SessionPhase} == {
        "PRE_OPEN",
        "OPENING",
        "DISCOVERY",
        "TREND_HOURS",
        "MIDDAY",
        "POWER_HOUR",
        "CLOSING",
        "POST_CLOSE",
        "EXPIRY",
        "EVENT",
    }


def test_regime_values():
    assert {e.value for e in MarketRegime} == {
        "UNKNOWN",
        "NO_TRADE",
        "RANGE",
        "ACCUMULATION",
        "BREAKOUT_UP",
        "BREAKOUT_DOWN",
        "TREND_UP",
        "TREND_DOWN",
        "TREND_EXHAUSTION",
        "REVERSAL",
        "NEWS_EVENT",
    }


def test_transition_values():
    assert {e.value for e in RegimeTransition} == {
        "NONE",
        "RANGE_TO_BREAKOUT",
        "BREAKOUT_TO_TREND",
        "TREND_TO_EXHAUSTION",
        "TREND_TO_REVERSAL",
        "REVERSAL_TO_TREND",
        "TREND_TO_RANGE",
        "RANGE_TO_RANGE",
        "UNKNOWN",
    }


def test_direction_values():
    assert {e.value for e in Direction} == {"LONG_FAVOURABLE", "SHORT_FAVOURABLE", "NONE"}


def test_position_size_values():
    assert {e.value for e in PositionSize} == {
        "FULL",
        "THREE_QUARTER",
        "HALF",
        "QUARTER",
        "ZERO",
    }


# ---- round-trip -----------------------------------------------------------


def _tradeable_snapshot(profile) -> MarketSnapshot:
    return MarketSnapshot(
        snapshot_id="snap-1",
        sequence=0,
        session_id="sess-1",
        timestamp=datetime(2026, 1, 1, 10, 30, tzinfo=timezone.utc),
        asset=profile,
        market_bias=MarketBias.BULLISH,
        session_phase=SessionPhase.TREND_HOURS,
        market_regime=MarketRegime.TREND_UP,
        previous_regime=MarketRegime.BREAKOUT_UP,
        regime_transition=RegimeTransition.BREAKOUT_TO_TREND,
        trend_strength=TrendStrength.STRONG,
        volatility=Volatility.NORMAL,
        market_structure=MarketStructure.HH_HL,
        confidence=72,
        market_quality=68,
        trade_allowed=True,
        recommended_direction=Direction.LONG_FAVOURABLE,
        recommended_strategies=[
            StrategyScore(
                strategy="CE_MOMENTUM",
                score=80,
                confidence=70,
                matched_rules=["hourly_ema_aligned_bull", "adx_rising"],
                missing_rules=[],
            )
        ],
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
        reasons=["hourly EMA stack bullish", "ADX rising through 25", "VWAP respected"],
        warnings=[],
    )


def test_strategy_score_round_trip():
    original = StrategyScore(
        strategy="ORB",
        score=55,
        confidence=60,
        matched_rules=["opening_range_break_up"],
        missing_rules=["adx_rising"],
    )
    j = original.model_dump_json()
    assert StrategyScore.model_validate_json(j) == original


def test_risk_recommendation_round_trip(zero_risk):
    j = zero_risk.model_dump_json()
    assert RiskRecommendation.model_validate_json(j) == zero_risk


def test_market_snapshot_round_trip(nifty_profile):
    snap = _tradeable_snapshot(nifty_profile)
    j = snap.model_dump_json()
    restored = MarketSnapshot.model_validate_json(j)
    assert restored == snap
    assert restored.schema_version == "4.0"


def test_market_snapshot_is_frozen(nifty_profile):
    snap = _tradeable_snapshot(nifty_profile)
    with pytest.raises(ValidationError):
        snap.confidence = 0  # type: ignore[misc]


def test_tradeable_false_forbids_strategies(nifty_profile, zero_risk):
    with pytest.raises(ValidationError):
        MarketSnapshot(
            snapshot_id="s",
            sequence=0,
            session_id="x",
            timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
            asset=nifty_profile,
            market_bias=MarketBias.NEUTRAL,
            session_phase=SessionPhase.MIDDAY,
            market_regime=MarketRegime.NO_TRADE,
            previous_regime=None,
            regime_transition=RegimeTransition.NONE,
            trend_strength=TrendStrength.SIDEWAYS,
            volatility=Volatility.LOW,
            market_structure=MarketStructure.MIXED,
            confidence=0,
            market_quality=0,
            trade_allowed=False,
            recommended_direction=Direction.NONE,
            recommended_strategies=[
                StrategyScore(
                    strategy="X",
                    score=10,
                    confidence=10,
                    matched_rules=[],
                    missing_rules=[],
                )
            ],
            risk=zero_risk,
            reasons=[],
            warnings=["trade disallowed"],
        )
