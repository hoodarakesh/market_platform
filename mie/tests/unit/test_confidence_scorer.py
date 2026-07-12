"""M4: Confidence scorer produces bounded 0-100 scores driven by config weights."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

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
from mie.feature_store import RAW_NAMESPACES, InMemoryFeatureStore
from mie.regime.rules_classifier import (
    CTX_BIAS,
    CTX_REGIME,
    CTX_SESSION_PHASE,
    CTX_STRUCTURE,
    CTX_TREND,
    CTX_VOLATILITY,
)
from mie.scoring import RuleConfidenceScorer


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


@pytest.fixture
def store() -> InMemoryFeatureStore:
    s = InMemoryFeatureStore()
    for ns in RAW_NAMESPACES:
        s.freeze(ns)
    return s


def _ctx(
    *,
    bias: MarketBias = MarketBias.NEUTRAL,
    trend: TrendStrength = TrendStrength.SIDEWAYS,
    vol: Volatility = Volatility.NORMAL,
    structure: MarketStructure = MarketStructure.MIXED,
    regime: MarketRegime = MarketRegime.RANGE,
    phase: SessionPhase = SessionPhase.MIDDAY,
) -> AnalyzerContext:
    return AnalyzerContext(
        values={
            CTX_BIAS: bias,
            CTX_TREND: trend,
            CTX_VOLATILITY: vol,
            CTX_STRUCTURE: structure,
            CTX_REGIME: regime,
            CTX_SESSION_PHASE: phase,
        }
    )


def test_bounded_in_0_100(cfg, store) -> None:
    result = RuleConfidenceScorer().score(store, cfg, _ctx())
    assert 0 <= result.value <= 100


def test_higher_when_all_components_strong(cfg, store) -> None:
    low = RuleConfidenceScorer().score(store, cfg, _ctx())
    high = RuleConfidenceScorer().score(
        store,
        cfg,
        _ctx(
            bias=MarketBias.BULLISH,
            trend=TrendStrength.STRONG,
            vol=Volatility.NORMAL,
            structure=MarketStructure.HH_HL,
            regime=MarketRegime.TREND_UP,
            phase=SessionPhase.TREND_HOURS,
        ),
    )
    assert high.value > low.value


def test_score_changes_when_weights_change(
    cfg, store, default_config_path: Path, tmp_path: Path
) -> None:
    """Acceptance: changing YAML changes scores with no code change."""

    ctx = _ctx(
        bias=MarketBias.BULLISH,
        trend=TrendStrength.STRONG,
        vol=Volatility.EXPLOSIVE,   # will penalize a re-weighted config
        structure=MarketStructure.HH_HL,
        regime=MarketRegime.TREND_UP,
        phase=SessionPhase.TREND_HOURS,
    )
    default_score = RuleConfidenceScorer().score(store, cfg, ctx).value

    raw = yaml.safe_load(default_config_path.read_text())
    # Push nearly all the confidence weight onto volatility, which is EXPLOSIVE in ctx.
    raw["confidence"]["weights"] = {
        "context": 0.05,
        "trend": 0.05,
        "volatility": 0.70,
        "structure": 0.05,
        "regime": 0.10,
        "session": 0.05,
    }
    tuned_path = tmp_path / "vol_heavy.yaml"
    tuned_path.write_text(yaml.safe_dump(raw))
    tuned_cfg = load_config(tuned_path)

    tuned_score = RuleConfidenceScorer().score(store, tuned_cfg, ctx).value
    assert tuned_score < default_score, (default_score, tuned_score)


def test_missing_ctx_key_warns_not_raises(cfg, store) -> None:
    # Drop `regime` from ctx.values — scorer should warn and count it as 0.
    ctx = AnalyzerContext(
        values={
            CTX_BIAS: MarketBias.BULLISH,
            CTX_TREND: TrendStrength.STRONG,
            CTX_VOLATILITY: Volatility.NORMAL,
            CTX_STRUCTURE: MarketStructure.HH_HL,
            CTX_SESSION_PHASE: SessionPhase.TREND_HOURS,
        }
    )
    result = RuleConfidenceScorer().score(store, cfg, ctx)
    assert any("market_regime" in w for w in result.warnings)


def test_reasons_include_per_component_breakdown(cfg, store) -> None:
    result = RuleConfidenceScorer().score(store, cfg, _ctx())
    for component in ("context", "trend", "volatility", "structure", "regime", "session"):
        assert any(f"confidence.{component}" in r for r in result.reasons), component
