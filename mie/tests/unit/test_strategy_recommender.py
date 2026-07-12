"""M5 acceptance: strategy recommender ranks profiles, respects config gates,
guarantees every returned score has non-empty ``matched_rules ∪ missing_rules``,
and re-ranks purely from config changes."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from mie.analyzers.base import AnalyzerContext
from mie.config import load_config
from mie.contracts import (
    Direction,
    MarketRegime,
    SessionPhase,
    TrendStrength,
    Volatility,
)
from mie.errors import MIEConfigError
from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)
from mie.recommend import DeclarativeStrategyRecommender, load_strategies
from mie.regime.rules_classifier import (
    CTX_CONFIDENCE,
    CTX_DIRECTION,
    CTX_QUALITY,
    CTX_REGIME,
    CTX_SESSION_PHASE,
    CTX_TREND,
    CTX_VOLATILITY,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STRATEGIES = REPO_ROOT / "config" / "strategies.yaml"


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


@pytest.fixture
def strategies():
    return load_strategies(DEFAULT_STRATEGIES)


@pytest.fixture
def recommender(strategies) -> DeclarativeStrategyRecommender:
    return DeclarativeStrategyRecommender(strategies)


def _tradeable_store() -> InMemoryFeatureStore:
    """Store hydrated with just enough data for the seeded rules to evaluate."""
    s = InMemoryFeatureStore()
    with s.as_writer(NamespaceOwner.FEATURE_BUILDER):
        # CE_MOMENTUM rule inputs.
        s.set("hourly.ema9", 101.0)
        s.set("hourly.ema20", 100.5)
        s.set("hourly.ema50", 99.5)
        s.set("hourly.adx", 25.0)
        s.set("hourly.adx_slope", 0.4)
        s.set("tf15.vwap_cross_count", 1)
        # ORB rule inputs.
        s.set("tf5.range_pct", 0.15)
        s.set("tf5.range_pct_avg", 0.10)
        # MEAN_REVERSION rule inputs.
        s.set("hourly.rsi", 32.0)
        s.set("tf15.close_over_vwap_pct", -1.2)
        # OPTION_SELLING inputs.
        s.set("option_chain.iv_atm", 12.5)
        s.set("option_chain.iv_atm_mean", 12.0)
        s.set("option_chain.pcr", 1.0)
    with s.as_writer(NamespaceOwner.MIE_SESSION):
        s.set("session.minutes_since_open", 30)
    for ns in RAW_NAMESPACES:
        s.freeze(ns)
    return s


def _bullish_trend_ctx(*, confidence: int = 80, quality: int = 80) -> AnalyzerContext:
    return AnalyzerContext(
        values={
            CTX_REGIME: MarketRegime.TREND_UP,
            CTX_VOLATILITY: Volatility.NORMAL,
            CTX_TREND: TrendStrength.STRONG,
            CTX_SESSION_PHASE: SessionPhase.TREND_HOURS,
            CTX_DIRECTION: Direction.LONG_FAVOURABLE,
            CTX_CONFIDENCE: confidence,
            CTX_QUALITY: quality,
        }
    )


# ---------------------------------------------------------------------------
# Behavior
# ---------------------------------------------------------------------------


def test_returns_ranked_list_for_tradeable_bullish_setup(recommender, cfg) -> None:
    result = recommender.recommend(_tradeable_store(), cfg, _bullish_trend_ctx())
    scores = result.value
    assert scores, "expected at least one strategy to survive the gates"
    # CE_MOMENTUM should top the list on a strong bullish trend.
    assert scores[0].strategy == "CE_MOMENTUM"
    # Sorted by score descending.
    for prev, nxt in zip(scores, scores[1:], strict=False):
        assert prev.score >= nxt.score, (prev, nxt)


def test_every_returned_score_has_nonempty_union(recommender, cfg) -> None:
    result = recommender.recommend(_tradeable_store(), cfg, _bullish_trend_ctx())
    assert result.value, "test relies on at least one strategy passing"
    for s in result.value:
        union = set(s.matched_rules) | set(s.missing_rules)
        assert union, f"{s.strategy} produced empty matched ∪ missing"


def test_direction_gate_filters_wrong_direction(recommender, cfg) -> None:
    ctx = _bullish_trend_ctx()
    ctx = AnalyzerContext(
        values={**ctx.values, CTX_DIRECTION: Direction.SHORT_FAVOURABLE},
    )
    result = recommender.recommend(_tradeable_store(), cfg, ctx)
    strategy_names = {s.strategy for s in result.value}
    assert "CE_MOMENTUM" not in strategy_names


def test_environment_zero_weight_filters_strategy(recommender, cfg) -> None:
    ctx = AnalyzerContext(
        values={
            CTX_REGIME: MarketRegime.NO_TRADE,   # no strategy scores this regime
            CTX_VOLATILITY: Volatility.NORMAL,
            CTX_TREND: TrendStrength.SIDEWAYS,
            CTX_SESSION_PHASE: SessionPhase.TREND_HOURS,
            CTX_DIRECTION: Direction.LONG_FAVOURABLE,
            CTX_CONFIDENCE: 80,
            CTX_QUALITY: 80,
        }
    )
    result = recommender.recommend(_tradeable_store(), cfg, ctx)
    assert result.value == []


def test_below_min_confidence_filters_strategy(recommender, cfg) -> None:
    ctx = _bullish_trend_ctx(confidence=30, quality=80)  # below default 40
    result = recommender.recommend(_tradeable_store(), cfg, ctx)
    assert result.value == []


def test_below_min_quality_filters_strategy(recommender, cfg) -> None:
    ctx = _bullish_trend_ctx(confidence=80, quality=30)  # below default 50
    result = recommender.recommend(_tradeable_store(), cfg, ctx)
    assert result.value == []


def test_missing_context_returns_empty_with_warning(recommender, cfg) -> None:
    ctx = AnalyzerContext(values={CTX_REGIME: MarketRegime.TREND_UP})  # missing others
    result = recommender.recommend(_tradeable_store(), cfg, ctx)
    assert result.value == []
    assert any("missing upstream context" in w for w in result.warnings)


def test_ranking_changes_when_yaml_changes(cfg, tmp_path: Path) -> None:
    """Acceptance: changing YAML changes rankings with no code change."""

    original = load_strategies(DEFAULT_STRATEGIES)
    default_recommender = DeclarativeStrategyRecommender(original)
    default_ranked = default_recommender.recommend(
        _tradeable_store(), cfg, _bullish_trend_ctx()
    ).value
    assert default_ranked, "test relies on default config producing at least one score"
    top = default_ranked[0].strategy

    # Rewrite: zero every weight for the current top so it drops out entirely.
    raw = yaml.safe_load(DEFAULT_STRATEGIES.read_text())
    profile = raw["strategies"][top]
    for section in ("regimes", "volatility", "trend", "sessions"):
        for k in profile[section]:
            profile[section][k] = 0.0
    tuned_path = tmp_path / "tuned.yaml"
    tuned_path.write_text(yaml.safe_dump(raw))

    tuned_recommender = DeclarativeStrategyRecommender(load_strategies(tuned_path))
    tuned_ranked = tuned_recommender.recommend(
        _tradeable_store(), cfg, _bullish_trend_ctx()
    ).value

    tuned_names = {s.strategy for s in tuned_ranked}
    assert top not in tuned_names, (
        f"{top} should have been filtered after zeroing its weights"
    )


def test_bad_expression_fails_at_load_not_evaluate(tmp_path: Path) -> None:
    """Acceptance: invalid config fails at load, not at evaluate() time."""
    raw = yaml.safe_load(DEFAULT_STRATEGIES.read_text())
    raw["strategies"]["CE_MOMENTUM"]["rules"][0]["require"] = "__import__('os')"
    broken = tmp_path / "broken.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(MIEConfigError, match="disallowed"):
        load_strategies(broken)


def test_seeded_yaml_loads() -> None:
    """The five seeded strategies must parse cleanly under the safe evaluator."""
    strategies = load_strategies(DEFAULT_STRATEGIES)
    assert set(strategies.strategies) == {
        "CE_MOMENTUM",
        "PE_MOMENTUM",
        "ORB",
        "MEAN_REVERSION",
        "OPTION_SELLING",
    }
