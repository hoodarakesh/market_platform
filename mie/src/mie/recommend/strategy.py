"""Layer 7 — Declarative strategy recommender.

Scoring model:

- ``env_weight = regime × volatility × trend × session`` where each factor is
  looked up in the strategy's weight table against the corresponding ctx
  value (missing key → 0.0 → strategy filtered out entirely).
- ``rule_hit_rate = |matched| / |rules|`` (guaranteed non-empty by the loader).
- ``score      = round(env_weight × rule_hit_rate × 100)`` clamped to ``[0, 100]``.
- ``confidence = round(rule_hit_rate × 100)``.

Filter gates (any of these drops the strategy from the ranked list):

- direction not in ``profile.directions``,
- ``env_weight <= 0``,
- ``ctx.values[CTX_CONFIDENCE] < profile.min_confidence``,
- ``ctx.values[CTX_QUALITY] < profile.min_quality``.

Ordering: score descending, then strategy name ascending for determinism.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..analyzers.base import AnalyzerContext, LayerResult
from ..contracts import (
    Direction,
    MarketRegime,
    SessionPhase,
    StrategyScore,
    TrendStrength,
    Volatility,
)
from ..regime.rules_classifier import (
    CTX_CONFIDENCE,
    CTX_DIRECTION,
    CTX_QUALITY,
    CTX_REGIME,
    CTX_SESSION_PHASE,
    CTX_TREND,
    CTX_VOLATILITY,
)
from .expr import evaluate_expression
from .strategy_profile import StrategiesConfig, StrategyProfile

if TYPE_CHECKING:
    from ..config import MIEConfig
    from ..feature_store.protocol import MarketFeatureStore


class DeclarativeStrategyRecommender:
    """Rank strategy profiles from a config against the current environment."""

    def __init__(self, strategies: StrategiesConfig) -> None:
        self._strategies = strategies

    def recommend(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,  # noqa: ARG002 - unused; kept for Protocol conformance
        ctx: AnalyzerContext,
    ) -> LayerResult:
        reasons: list[str] = []
        warnings: list[str] = []

        v = ctx.values
        regime: MarketRegime | None = v.get(CTX_REGIME)
        volatility: Volatility | None = v.get(CTX_VOLATILITY)
        trend: TrendStrength | None = v.get(CTX_TREND)
        session: SessionPhase | None = v.get(CTX_SESSION_PHASE)
        direction: Direction | None = v.get(CTX_DIRECTION)
        conf: int = int(v.get(CTX_CONFIDENCE) or 0)
        quality: int = int(v.get(CTX_QUALITY) or 0)

        missing_ctx = [
            name
            for name, val in (
                (CTX_REGIME, regime),
                (CTX_VOLATILITY, volatility),
                (CTX_TREND, trend),
                (CTX_SESSION_PHASE, session),
                (CTX_DIRECTION, direction),
            )
            if val is None
        ]
        if missing_ctx:
            warnings.append(f"strategy layer missing upstream context: {missing_ctx}")
            return LayerResult(value=[], reasons=reasons, warnings=warnings, features_read=[])

        ranked: list[StrategyScore] = []
        # Union the store keys of every rule that actually got evaluated
        # (i.e. the strategy passed the direction / env / conf / quality
        # gates). Rules on a filtered-out strategy don't run, so their keys
        # don't count.
        keys_touched: set[str] = set()
        for name, profile in self._strategies.strategies.items():
            score = self._score_one(name, profile, store, regime, volatility, trend, session,
                                    direction, conf, quality, reasons, keys_touched)
            if score is not None:
                ranked.append(score)

        ranked.sort(key=lambda s: (-s.score, s.strategy))
        if ranked:
            reasons.append(
                "ranked strategies: " + ", ".join(f"{s.strategy}({s.score})" for s in ranked)
            )
        else:
            reasons.append("no strategy passed the environment / confidence / quality gates")
        return LayerResult(
            value=ranked,
            reasons=reasons,
            warnings=warnings,
            features_read=sorted(keys_touched),
        )

    # -------------------------------------------------------------------
    # per-strategy scoring
    # -------------------------------------------------------------------

    def _score_one(
        self,
        name: str,
        profile: StrategyProfile,
        store: MarketFeatureStore,
        regime: MarketRegime,
        volatility: Volatility,
        trend: TrendStrength,
        session: SessionPhase,
        direction: Direction,
        confidence_score: int,
        quality_score: int,
        reasons: list[str],
        keys_touched: set[str],
    ) -> StrategyScore | None:
        # Direction gate.
        if direction not in profile.directions:
            reasons.append(
                f"{name}: direction {direction.value} not in {[d.value for d in profile.directions]} — skip"
            )
            return None

        env = (
            profile.regimes.get(regime, 0.0)
            * profile.volatility.get(volatility, 0.0)
            * profile.trend.get(trend, 0.0)
            * profile.sessions.get(session, 0.0)
        )
        if env <= 0.0:
            reasons.append(f"{name}: environment weight = 0 — skip")
            return None

        # Confidence / quality gates (per-strategy overrides on top of engine gates).
        if confidence_score < profile.min_confidence:
            reasons.append(
                f"{name}: confidence {confidence_score} < min_confidence {profile.min_confidence} — skip"
            )
            return None
        if quality_score < profile.min_quality:
            reasons.append(
                f"{name}: quality {quality_score} < min_quality {profile.min_quality} — skip"
            )
            return None

        matched: list[str] = []
        missing: list[str] = []
        for rule in profile.rules:
            # ``rule.tree`` is populated at load time by ``StrategiesConfig``.
            if rule.tree is None:  # pragma: no cover - guarded by loader
                missing.append(rule.id)
                continue
            # Record the keys this rule references before evaluating so the
            # layer's ``features_read`` mirrors what the safe evaluator will
            # actually look up in ``store``.
            keys_touched.update(rule.store_keys)
            if evaluate_expression(rule.tree, store):
                matched.append(rule.id)
            else:
                missing.append(rule.id)

        rule_hit_rate = len(matched) / len(profile.rules)
        score = _clamp_int(env * rule_hit_rate * 100)
        confidence = _clamp_int(rule_hit_rate * 100)

        return StrategyScore(
            strategy=name,
            score=score,
            confidence=confidence,
            matched_rules=matched,
            missing_rules=missing,
        )


def _clamp_int(value: float) -> int:
    return max(0, min(100, int(round(value))))


__all__ = ["DeclarativeStrategyRecommender"]
