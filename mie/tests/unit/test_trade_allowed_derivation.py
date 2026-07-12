"""M4 acceptance: both failure modes (low quality / high confidence and
low confidence / high quality) are reachable and correctly produce
``trade_allowed=False``. The tradeable case is reachable too."""

from __future__ import annotations

from pathlib import Path

import pytest

from mie.analyzers.base import AnalyzerContext
from mie.config import load_config
from mie.contracts import (
    MarketBias,
    MarketRegime,
    MarketStructure,
    SessionPhase,
    TrendStrength,
    Volatility,
)
from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)
from mie.regime.rules_classifier import (
    CTX_BIAS,
    CTX_REGIME,
    CTX_SESSION_PHASE,
    CTX_STRUCTURE,
    CTX_TREND,
    CTX_VOLATILITY,
)
from mie.scoring import RuleConfidenceScorer, RuleQualityScorer, is_trade_allowed


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


def _store(breadth: float) -> InMemoryFeatureStore:
    s = InMemoryFeatureStore()
    with s.as_writer(NamespaceOwner.FEATURE_BUILDER):
        s.set("external.breadth", breadth)
    for ns in RAW_NAMESPACES:
        s.freeze(ns)
    return s


def _run(cfg, store, values) -> tuple[int, int]:
    ctx = AnalyzerContext(values=values)
    c = RuleConfidenceScorer().score(store, cfg, ctx).value
    q = RuleQualityScorer().score(store, cfg, ctx).value
    return c, q


def test_high_confidence_low_quality_disallows_trade(cfg) -> None:
    """Trend-day setup but with EXPLOSIVE volatility and a mid-band session
    that drags quality below ``min_quality_to_trade``."""
    values = {
        CTX_BIAS: MarketBias.BULLISH,
        CTX_TREND: TrendStrength.STRONG,
        CTX_VOLATILITY: Volatility.EXPLOSIVE,
        CTX_STRUCTURE: MarketStructure.MIXED,
        CTX_REGIME: MarketRegime.TREND_UP,
        CTX_SESSION_PHASE: SessionPhase.CLOSING,
    }
    store = _store(0.2)
    confidence, quality = _run(cfg, store, values)

    assert confidence >= cfg.scoring.min_confidence_to_trade, confidence
    assert quality < cfg.scoring.min_quality_to_trade, quality
    assert not is_trade_allowed(confidence, quality, reasons_count=10, config=cfg)


def test_low_confidence_high_quality_disallows_trade(cfg) -> None:
    """Calm, structured session with weak directional signal — good
    environment but nothing to trade off of."""
    values = {
        CTX_BIAS: MarketBias.NEUTRAL,
        CTX_TREND: TrendStrength.SIDEWAYS,
        CTX_VOLATILITY: Volatility.NORMAL,
        CTX_STRUCTURE: MarketStructure.MIXED,
        CTX_REGIME: MarketRegime.UNKNOWN,
        CTX_SESSION_PHASE: SessionPhase.TREND_HOURS,
    }
    store = _store(1.0)
    confidence, quality = _run(cfg, store, values)

    assert confidence < cfg.scoring.min_confidence_to_trade, confidence
    assert quality >= cfg.scoring.min_quality_to_trade, quality
    assert not is_trade_allowed(confidence, quality, reasons_count=10, config=cfg)


def test_high_confidence_high_quality_allows_trade(cfg) -> None:
    """Positive control — the tradeable path must also be reachable."""
    values = {
        CTX_BIAS: MarketBias.BULLISH,
        CTX_TREND: TrendStrength.STRONG,
        CTX_VOLATILITY: Volatility.NORMAL,
        CTX_STRUCTURE: MarketStructure.HH_HL,
        CTX_REGIME: MarketRegime.TREND_UP,
        CTX_SESSION_PHASE: SessionPhase.TREND_HOURS,
    }
    store = _store(0.8)
    confidence, quality = _run(cfg, store, values)

    assert confidence >= cfg.scoring.min_confidence_to_trade
    assert quality >= cfg.scoring.min_quality_to_trade
    assert is_trade_allowed(confidence, quality, reasons_count=cfg.scoring.min_reasons_to_trade, config=cfg)


def test_reasons_count_gate_blocks_trade(cfg) -> None:
    """Even with both scores clearing, too few reasons still disallows."""
    assert not is_trade_allowed(
        confidence=90,
        quality=90,
        reasons_count=cfg.scoring.min_reasons_to_trade - 1,
        config=cfg,
    )
