"""M4: Quality scorer produces bounded 0-100 scores; reads external.breadth from store."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from mie.analyzers.base import AnalyzerContext
from mie.config import load_config
from mie.contracts import MarketStructure, SessionPhase, TrendStrength, Volatility
from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)
from mie.regime.rules_classifier import (
    CTX_SESSION_PHASE,
    CTX_STRUCTURE,
    CTX_TREND,
    CTX_VOLATILITY,
)
from mie.scoring import RuleQualityScorer


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


def _store(breadth: float | None = None) -> InMemoryFeatureStore:
    s = InMemoryFeatureStore()
    if breadth is not None:
        with s.as_writer(NamespaceOwner.FEATURE_BUILDER):
            s.set("external.breadth", breadth)
    for ns in RAW_NAMESPACES:
        s.freeze(ns)
    return s


def _ctx(
    *,
    trend: TrendStrength = TrendStrength.STRONG,
    vol: Volatility = Volatility.NORMAL,
    structure: MarketStructure = MarketStructure.HH_HL,
    phase: SessionPhase = SessionPhase.TREND_HOURS,
) -> AnalyzerContext:
    return AnalyzerContext(
        values={
            CTX_TREND: trend,
            CTX_VOLATILITY: vol,
            CTX_STRUCTURE: structure,
            CTX_SESSION_PHASE: phase,
        }
    )


def test_bounded_in_0_100(cfg) -> None:
    result = RuleQualityScorer().score(_store(0.7), cfg, _ctx())
    assert 0 <= result.value <= 100


def test_explosive_volatility_drops_quality(cfg) -> None:
    calm = RuleQualityScorer().score(_store(0.7), cfg, _ctx(vol=Volatility.NORMAL))
    explosive = RuleQualityScorer().score(_store(0.7), cfg, _ctx(vol=Volatility.EXPLOSIVE))
    assert explosive.value < calm.value


def test_breadth_from_store_moves_score(cfg) -> None:
    weak = RuleQualityScorer().score(_store(0.1), cfg, _ctx())
    strong = RuleQualityScorer().score(_store(0.95), cfg, _ctx())
    assert strong.value > weak.value


def test_missing_breadth_defaults_to_midpoint(cfg) -> None:
    result = RuleQualityScorer().score(_store(None), cfg, _ctx())
    assert any("external.breadth missing" in w for w in result.warnings)
    assert 0 <= result.value <= 100


def test_breadth_percentage_input_accepted(cfg) -> None:
    fractional = RuleQualityScorer().score(_store(0.7), cfg, _ctx()).value
    percentage = RuleQualityScorer().score(_store(70.0), cfg, _ctx()).value
    assert fractional == percentage


def test_score_changes_when_weights_change(
    cfg, default_config_path: Path, tmp_path: Path
) -> None:
    """Acceptance: changing YAML changes scores with no code change."""
    ctx = _ctx(vol=Volatility.EXPLOSIVE)  # explosive dampens the volatility component
    store = _store(0.7)
    default_score = RuleQualityScorer().score(store, cfg, ctx).value

    raw = yaml.safe_load(default_config_path.read_text())
    raw["quality"]["weights"] = {
        "volatility": 0.60,   # dominant weight on the low-scoring component
        "trend": 0.10,
        "structure": 0.10,
        "session": 0.10,
        "breadth": 0.10,
    }
    tuned_path = tmp_path / "vol_heavy_quality.yaml"
    tuned_path.write_text(yaml.safe_dump(raw))
    tuned_cfg = load_config(tuned_path)

    tuned_score = RuleQualityScorer().score(store, tuned_cfg, ctx).value
    assert tuned_score < default_score, (default_score, tuned_score)


def test_reasons_include_per_component_breakdown(cfg) -> None:
    result = RuleQualityScorer().score(_store(0.5), cfg, _ctx())
    for component in ("volatility", "trend", "structure", "session", "breadth"):
        assert any(f"quality.{component}" in r for r in result.reasons), component
