"""M3 acceptance: all 11 ``MarketRegime`` values are reachable via the
rule-based classifier, and ``UNKNOWN`` behavior on degraded input is verified.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from mie.analyzers.base import AnalyzerContext
from mie.config import load_config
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
from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)
from mie.regime import RuleRegimeClassifier
from mie.regime.rules_classifier import (
    CTX_BIAS,
    CTX_DEGRADED,
    CTX_SESSION_PHASE,
    CTX_STRUCTURE,
    CTX_TREND,
    CTX_VOLATILITY,
)

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


@pytest.fixture
def empty_store() -> InMemoryFeatureStore:
    store = InMemoryFeatureStore()
    for ns in RAW_NAMESPACES:
        store.freeze(ns)
    return store


def _values(
    *,
    bias: MarketBias = MarketBias.NEUTRAL,
    phase: SessionPhase = SessionPhase.TREND_HOURS,
    trend: TrendStrength = TrendStrength.SIDEWAYS,
    volatility: Volatility = Volatility.NORMAL,
    structure: MarketStructure = MarketStructure.MIXED,
    degraded: bool = False,
) -> dict:
    return {
        CTX_BIAS: bias,
        CTX_SESSION_PHASE: phase,
        CTX_TREND: trend,
        CTX_VOLATILITY: volatility,
        CTX_STRUCTURE: structure,
        CTX_DEGRADED: degraded,
    }


def _prev_snapshot(profile, regime: MarketRegime) -> MarketSnapshot:
    return MarketSnapshot(
        snapshot_id="prev",
        sequence=0,
        session_id="s",
        timestamp=datetime(2026, 1, 7, 10, 0, tzinfo=timezone.utc),
        asset=profile,
        market_bias=MarketBias.NEUTRAL,
        session_phase=SessionPhase.TREND_HOURS,
        market_regime=regime,
        previous_regime=None,
        regime_transition=RegimeTransition.NONE,
        trend_strength=TrendStrength.SIDEWAYS,
        volatility=Volatility.NORMAL,
        market_structure=MarketStructure.MIXED,
        confidence=0,
        market_quality=0,
        trade_allowed=False,
        recommended_direction=Direction.NONE,
        recommended_strategies=[],
        risk=RiskRecommendation(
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
        ),
        reasons=[],
        warnings=[],
    )


# ---------------------------------------------------------------------------
# Reachability — one test per regime value.
# ---------------------------------------------------------------------------


def test_unknown_when_degraded(empty_store, cfg) -> None:
    ctx = AnalyzerContext(values=_values(degraded=True))
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.UNKNOWN


def test_unknown_when_upstream_context_missing(empty_store, cfg) -> None:
    # No session_phase / trend / etc.
    ctx = AnalyzerContext(values={CTX_BIAS: MarketBias.NEUTRAL})
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.UNKNOWN
    assert any("missing upstream context" in r for r in result.reasons)


def test_news_event_when_session_is_event(empty_store, cfg) -> None:
    ctx = AnalyzerContext(values=_values(phase=SessionPhase.EVENT))
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.NEWS_EVENT


@pytest.mark.parametrize("phase", [SessionPhase.PRE_OPEN, SessionPhase.POST_CLOSE])
def test_no_trade_when_market_closed(empty_store, cfg, phase) -> None:
    ctx = AnalyzerContext(values=_values(phase=phase))
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.NO_TRADE


def test_range_when_compression_and_sideways(empty_store, cfg) -> None:
    ctx = AnalyzerContext(
        values=_values(
            structure=MarketStructure.COMPRESSION,
            trend=TrendStrength.SIDEWAYS,
        )
    )
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.RANGE


def test_accumulation_when_structure_calls_it(empty_store, cfg) -> None:
    ctx = AnalyzerContext(
        values=_values(structure=MarketStructure.ACCUMULATION, trend=TrendStrength.WEAK)
    )
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.ACCUMULATION


def test_breakout_up_on_bullish_expansion(empty_store, cfg) -> None:
    ctx = AnalyzerContext(
        values=_values(
            bias=MarketBias.BULLISH,
            trend=TrendStrength.WEAK,  # keep trend below STRONG so the trend branch doesn't fire
            structure=MarketStructure.EXPANSION,
        )
    )
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.BREAKOUT_UP


def test_breakout_down_on_bearish_expansion(empty_store, cfg) -> None:
    ctx = AnalyzerContext(
        values=_values(
            bias=MarketBias.BEARISH,
            trend=TrendStrength.WEAK,
            structure=MarketStructure.EXPANSION,
        )
    )
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.BREAKOUT_DOWN


def test_trend_up_when_strong_bullish(empty_store, cfg) -> None:
    ctx = AnalyzerContext(
        values=_values(
            bias=MarketBias.BULLISH,
            trend=TrendStrength.STRONG,
            structure=MarketStructure.HH_HL,
        )
    )
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.TREND_UP


def test_trend_down_when_strong_bearish(empty_store, cfg) -> None:
    ctx = AnalyzerContext(
        values=_values(
            bias=MarketBias.BEARISH,
            trend=TrendStrength.STRONG,
            structure=MarketStructure.LH_LL,
        )
    )
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.TREND_DOWN


def test_trend_exhaustion_via_rsi(cfg, nifty_profile) -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("hourly.rsi", cfg.regime.exhaustion_rsi + 1.0)
    for ns in RAW_NAMESPACES:
        store.freeze(ns)
    ctx = AnalyzerContext(
        previous_snapshot=_prev_snapshot(nifty_profile, MarketRegime.TREND_UP),
        values=_values(
            bias=MarketBias.BULLISH,
            trend=TrendStrength.STRONG,
            structure=MarketStructure.HH_HL,
        ),
    )
    result = RuleRegimeClassifier().classify(store, cfg, ctx)
    assert result.value is MarketRegime.TREND_EXHAUSTION


def test_trend_exhaustion_via_explosive_volatility(empty_store, cfg, nifty_profile) -> None:
    ctx = AnalyzerContext(
        previous_snapshot=_prev_snapshot(nifty_profile, MarketRegime.TREND_DOWN),
        values=_values(
            bias=MarketBias.BEARISH,
            trend=TrendStrength.STRONG,
            volatility=Volatility.EXPLOSIVE,
            structure=MarketStructure.LH_LL,
        ),
    )
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.TREND_EXHAUSTION


def test_reversal_when_prior_up_and_now_bearish(empty_store, cfg, nifty_profile) -> None:
    ctx = AnalyzerContext(
        previous_snapshot=_prev_snapshot(nifty_profile, MarketRegime.TREND_UP),
        values=_values(bias=MarketBias.BEARISH, trend=TrendStrength.WEAK),
    )
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.REVERSAL


def test_reversal_when_prior_down_and_now_bullish(empty_store, cfg, nifty_profile) -> None:
    ctx = AnalyzerContext(
        previous_snapshot=_prev_snapshot(nifty_profile, MarketRegime.TREND_DOWN),
        values=_values(bias=MarketBias.BULLISH, trend=TrendStrength.WEAK),
    )
    result = RuleRegimeClassifier().classify(empty_store, cfg, ctx)
    assert result.value is MarketRegime.REVERSAL


# ---------------------------------------------------------------------------
# Coverage sanity — every MarketRegime value has been produced by at least one
# test in this module.
# ---------------------------------------------------------------------------


def test_all_eleven_regimes_reachable(cfg, nifty_profile) -> None:
    """One-shot exhaustive check: hit every enum value through some path."""

    seen: set[MarketRegime] = set()

    def _seen(regime: MarketRegime, ctx: AnalyzerContext, store=None) -> None:
        s = store if store is not None else InMemoryFeatureStore()
        if store is None:
            for ns in RAW_NAMESPACES:
                s.freeze(ns)
        result = RuleRegimeClassifier().classify(s, cfg, ctx)
        assert result.value is regime, (regime, result.value, result.reasons)
        seen.add(regime)

    _seen(MarketRegime.UNKNOWN, AnalyzerContext(values=_values(degraded=True)))
    _seen(MarketRegime.NEWS_EVENT, AnalyzerContext(values=_values(phase=SessionPhase.EVENT)))
    _seen(MarketRegime.NO_TRADE, AnalyzerContext(values=_values(phase=SessionPhase.PRE_OPEN)))
    _seen(
        MarketRegime.RANGE,
        AnalyzerContext(
            values=_values(structure=MarketStructure.COMPRESSION, trend=TrendStrength.SIDEWAYS)
        ),
    )
    _seen(
        MarketRegime.ACCUMULATION,
        AnalyzerContext(values=_values(structure=MarketStructure.ACCUMULATION)),
    )
    _seen(
        MarketRegime.BREAKOUT_UP,
        AnalyzerContext(
            values=_values(
                bias=MarketBias.BULLISH,
                trend=TrendStrength.WEAK,
                structure=MarketStructure.EXPANSION,
            )
        ),
    )
    _seen(
        MarketRegime.BREAKOUT_DOWN,
        AnalyzerContext(
            values=_values(
                bias=MarketBias.BEARISH,
                trend=TrendStrength.WEAK,
                structure=MarketStructure.EXPANSION,
            )
        ),
    )
    _seen(
        MarketRegime.TREND_UP,
        AnalyzerContext(
            values=_values(
                bias=MarketBias.BULLISH,
                trend=TrendStrength.STRONG,
                structure=MarketStructure.HH_HL,
            )
        ),
    )
    _seen(
        MarketRegime.TREND_DOWN,
        AnalyzerContext(
            values=_values(
                bias=MarketBias.BEARISH,
                trend=TrendStrength.STRONG,
                structure=MarketStructure.LH_LL,
            )
        ),
    )
    _seen(
        MarketRegime.TREND_EXHAUSTION,
        AnalyzerContext(
            previous_snapshot=_prev_snapshot(nifty_profile, MarketRegime.TREND_DOWN),
            values=_values(
                bias=MarketBias.BEARISH,
                trend=TrendStrength.STRONG,
                volatility=Volatility.EXPLOSIVE,
                structure=MarketStructure.LH_LL,
            ),
        ),
    )
    _seen(
        MarketRegime.REVERSAL,
        AnalyzerContext(
            previous_snapshot=_prev_snapshot(nifty_profile, MarketRegime.TREND_UP),
            values=_values(bias=MarketBias.BEARISH, trend=TrendStrength.WEAK),
        ),
    )

    assert seen == set(MarketRegime), f"missing regimes: {set(MarketRegime) - seen}"
