"""M1 acceptance: every analyzer's declared ``features_read`` matches what it
actually consults from the store.

Mechanism: wrap the store in a recorder that captures every ``get``,
``get_series``, ``exists``, and ``group`` call, then compare the recorded
set to the analyzer's declaration. Strict equality — any drift fails.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from mie.analyzers import (
    AnalyzerContext,
    RuleContextAnalyzer,
    RuleSessionAnalyzer,
    RuleStructureAnalyzer,
    RuleTrendAnalyzer,
    RuleVolatilityAnalyzer,
)
from mie.config import load_config
from mie.contracts import (
    Direction,
    MarketBias,
    MarketRegime,
    MarketStructure,
    SessionPhase,
    TrendStrength,
    Volatility,
)
from mie.feature_store import (
    InMemoryFeatureStore,
)
from mie.recommend import DeclarativeStrategyRecommender, load_strategies
from mie.recommend.risk import RuleRiskRecommender
from mie.regime import RuleRegimeClassifier, RuleTransitionDetector
from mie.regime.rules_classifier import (
    CTX_BIAS,
    CTX_CONFIDENCE,
    CTX_DIRECTION,
    CTX_QUALITY,
    CTX_REGIME,
    CTX_SESSION_PHASE,
    CTX_STRUCTURE,
    CTX_TREND,
    CTX_VOLATILITY,
)
from mie.scoring import RuleConfidenceScorer, RuleQualityScorer
from tests.fixtures.builder import build_store_from_yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "fixtures"
CONFIG = REPO_ROOT / "config"
IST = ZoneInfo("Asia/Kolkata")


class RecordingStore:
    """Transparent wrapper — forwards to a real store and records read keys."""

    def __init__(self, backing) -> None:
        self._backing = backing
        self.reads: set[str] = set()

    # --- Reads (recorded) ---
    def get(self, key: str):
        self.reads.add(key)
        return self._backing.get(key)

    def get_series(self, key: str, n: int):
        self.reads.add(key)
        return self._backing.get_series(key, n)

    def exists(self, key: str) -> bool:
        self.reads.add(key)
        return self._backing.exists(key)

    def group(self, namespace: str):
        result = self._backing.group(namespace)
        for k in result:
            self.reads.add(f"{namespace}.{k}")
        return result

    # --- Everything else passes through ---
    def __getattr__(self, name: str) -> Any:
        return getattr(self._backing, name)


@pytest.fixture
def cfg():
    return load_config(CONFIG / "mie_default.yaml")


@pytest.fixture
def hydrated_store() -> InMemoryFeatureStore:
    return build_store_from_yaml(FIXTURES / "trend_up_day.yaml")


# ---------------------------------------------------------------------------
# Layers 1–4 — each analyzer's declaration must match its actual reads.
# ---------------------------------------------------------------------------


def _assert_no_drift(analyzer_name: str, declared: list[str], recorded: set[str]) -> None:
    declared_set = set(declared)
    only_declared = declared_set - recorded
    only_recorded = recorded - declared_set
    assert not (only_declared or only_recorded), (
        f"{analyzer_name}: features_read drift.\n"
        f"  declared but not read: {sorted(only_declared)}\n"
        f"  read but not declared: {sorted(only_recorded)}"
    )


def test_context_features_read_matches_actual(cfg, hydrated_store) -> None:
    rec = RecordingStore(hydrated_store)
    result = RuleContextAnalyzer().analyze(rec, cfg, AnalyzerContext())
    _assert_no_drift("context", result.features_read, rec.reads)


def test_session_features_read_matches_actual(cfg, hydrated_store, nifty_profile) -> None:
    rec = RecordingStore(hydrated_store)
    ctx = AnalyzerContext(
        timestamp=datetime(2026, 1, 7, 11, 0, tzinfo=IST),
        asset=nifty_profile,
    )
    result = RuleSessionAnalyzer().analyze(rec, cfg, ctx)
    _assert_no_drift("session", result.features_read, rec.reads)


def test_trend_features_read_matches_actual(cfg, hydrated_store) -> None:
    rec = RecordingStore(hydrated_store)
    result = RuleTrendAnalyzer().analyze(rec, cfg, AnalyzerContext())
    _assert_no_drift("trend", result.features_read, rec.reads)


def test_volatility_features_read_matches_actual(cfg, hydrated_store) -> None:
    rec = RecordingStore(hydrated_store)
    result = RuleVolatilityAnalyzer().analyze(rec, cfg, AnalyzerContext())
    _assert_no_drift("volatility", result.features_read, rec.reads)


def test_structure_features_read_matches_actual(cfg, hydrated_store) -> None:
    rec = RecordingStore(hydrated_store)
    result = RuleStructureAnalyzer().analyze(rec, cfg, AnalyzerContext())
    _assert_no_drift("structure", result.features_read, rec.reads)


# ---------------------------------------------------------------------------
# Layer 5 (regime) — the reversal branch skips the store entirely, so we
# exercise both the RSI-touching path and a pre-RSI early-exit path.
# ---------------------------------------------------------------------------


def _regime_ctx(**overrides) -> AnalyzerContext:
    base = {
        CTX_BIAS: MarketBias.BULLISH,
        CTX_SESSION_PHASE: SessionPhase.TREND_HOURS,
        CTX_TREND: TrendStrength.STRONG,
        CTX_VOLATILITY: Volatility.NORMAL,
        CTX_STRUCTURE: MarketStructure.HH_HL,
    }
    base.update(overrides)
    return AnalyzerContext(values=base)


def test_regime_reads_rsi_when_reaching_that_branch(cfg, hydrated_store) -> None:
    rec = RecordingStore(hydrated_store)
    result = RuleRegimeClassifier().classify(rec, cfg, _regime_ctx())
    _assert_no_drift("regime (trend branch)", result.features_read, rec.reads)


def test_regime_no_store_reads_on_early_exit(cfg, hydrated_store) -> None:
    """Market-closed short-circuit skips the store — declaration must too."""
    rec = RecordingStore(hydrated_store)
    result = RuleRegimeClassifier().classify(
        rec, cfg, _regime_ctx(**{CTX_SESSION_PHASE: SessionPhase.PRE_OPEN})
    )
    assert result.value is MarketRegime.NO_TRADE
    _assert_no_drift("regime (pre-open branch)", result.features_read, rec.reads)


# ---------------------------------------------------------------------------
# Layer 5b (transition) — pure lookup, no store reads.
# ---------------------------------------------------------------------------


def test_transition_declares_no_reads(cfg, hydrated_store) -> None:
    rec = RecordingStore(hydrated_store)
    result = RuleTransitionDetector().detect(
        MarketRegime.TREND_UP, MarketRegime.BREAKOUT_UP, cfg
    )
    assert rec.reads == set()  # sanity: recorder saw nothing (we passed it in but detector doesn't take it)
    _assert_no_drift("transition", result.features_read, rec.reads)


# ---------------------------------------------------------------------------
# Layers 6a / 6b — confidence has no store reads, quality reads breadth.
# ---------------------------------------------------------------------------


def _scoring_ctx() -> AnalyzerContext:
    return AnalyzerContext(
        values={
            CTX_BIAS: MarketBias.BULLISH,
            CTX_TREND: TrendStrength.STRONG,
            CTX_VOLATILITY: Volatility.NORMAL,
            CTX_STRUCTURE: MarketStructure.HH_HL,
            CTX_REGIME: MarketRegime.TREND_UP,
            CTX_SESSION_PHASE: SessionPhase.TREND_HOURS,
        }
    )


def test_confidence_features_read_matches_actual(cfg, hydrated_store) -> None:
    rec = RecordingStore(hydrated_store)
    result = RuleConfidenceScorer().score(rec, cfg, _scoring_ctx())
    _assert_no_drift("confidence", result.features_read, rec.reads)


def test_quality_features_read_matches_actual(cfg, hydrated_store) -> None:
    rec = RecordingStore(hydrated_store)
    result = RuleQualityScorer().score(rec, cfg, _scoring_ctx())
    _assert_no_drift("quality", result.features_read, rec.reads)


# ---------------------------------------------------------------------------
# Layer 7 (strategy) — features_read is a union over evaluated rules.
# The declaration is a static extract from rule ASTs, not runtime-recorded,
# so we compare declared ⊇ actual (some rules may short-circuit before the
# evaluator touches every key).
# ---------------------------------------------------------------------------


def test_strategy_declared_features_read_covers_actual(cfg) -> None:
    """The recommender's declared union must cover every key its evaluator
    actually consulted. This is a superset check, not strict equality, because
    the safe evaluator short-circuits ``and``/``or`` before reading every
    declared key."""
    from tests.unit.test_strategy_recommender import _tradeable_store

    strategies = load_strategies(CONFIG / "strategies.yaml")
    recommender = DeclarativeStrategyRecommender(strategies)
    store = _tradeable_store()
    rec = RecordingStore(store)

    ctx = AnalyzerContext(
        values={
            CTX_REGIME: MarketRegime.TREND_UP,
            CTX_VOLATILITY: Volatility.NORMAL,
            CTX_TREND: TrendStrength.STRONG,
            CTX_SESSION_PHASE: SessionPhase.TREND_HOURS,
            CTX_DIRECTION: Direction.LONG_FAVOURABLE,
            CTX_CONFIDENCE: 80,
            CTX_QUALITY: 80,
        }
    )
    result = recommender.recommend(rec, cfg, ctx)
    declared = set(result.features_read)
    assert rec.reads.issubset(declared), (
        f"strategy actual reads not covered by declaration.\n"
        f"  actual: {sorted(rec.reads)}\n"
        f"  declared: {sorted(declared)}"
    )


# ---------------------------------------------------------------------------
# Layer 8 (risk) — no store reads.
# ---------------------------------------------------------------------------


def test_risk_declares_no_reads(cfg, hydrated_store) -> None:
    rec = RecordingStore(hydrated_store)
    ctx = AnalyzerContext(values={CTX_REGIME: MarketRegime.TREND_UP})
    result = RuleRiskRecommender().recommend(rec, cfg, ctx)
    _assert_no_drift("risk", result.features_read, rec.reads)
