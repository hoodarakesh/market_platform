"""Layer 8 — Rule-based risk recommender.

Looks up the current regime in ``config.risk.levels`` and returns the
matching ``RiskRecommendation``. Falls back to the ``UNKNOWN`` level if the
regime isn't registered (pydantic guarantees ``UNKNOWN`` and ``NO_TRADE``
exist thanks to the M0-seeded YAML, but we still validate defensively so a
hand-written config can't crash ``evaluate()``).

The recommender is regime-agnostic in one respect: whether the trade is
actually allowed. Zeroing risk when ``trade_allowed=False`` is the engine's
job (§10), not this layer's. The engine calls ``zeroed_risk(config)`` on the
disallowed path to produce a governance-consistent recommendation.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..analyzers.base import AnalyzerContext, LayerResult
from ..contracts import (
    HoldingTime,
    MarketRegime,
    PositionSize,
    RiskRecommendation,
    StopLossType,
    TargetType,
)
from ..regime.rules_classifier import CTX_REGIME

if TYPE_CHECKING:
    from ..config import MIEConfig, RiskLevel
    from ..feature_store.protocol import MarketFeatureStore

_FALLBACK_LEVEL_KEY = "UNKNOWN"


class RuleRiskRecommender:
    """Regime → ``RiskRecommendation`` via ``config.risk.levels`` lookup."""

    def recommend(
        self,
        store: MarketFeatureStore,  # noqa: ARG002 - risk is state-only in v1
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult:
        reasons: list[str] = []
        warnings: list[str] = []

        regime: MarketRegime | None = ctx.values.get(CTX_REGIME)
        if regime is None:
            warnings.append("risk layer missing CTX_REGIME; falling back to UNKNOWN level")
            level = _lookup(config, _FALLBACK_LEVEL_KEY, warnings)
            regime_label = _FALLBACK_LEVEL_KEY
        else:
            regime_label = regime.value
            level = config.risk.levels.get(regime_label)
            if level is None:
                warnings.append(
                    f"risk.levels has no entry for {regime_label!r}; using UNKNOWN fallback"
                )
                level = _lookup(config, _FALLBACK_LEVEL_KEY, warnings)

        risk = _to_risk_recommendation(level)
        reasons.append(
            f"risk from {regime_label} → size {risk.position_size.value} "
            f"(risk_pct={risk.risk_percent}, max_trades={risk.max_trades_today})"
        )
        return LayerResult(
            value=risk,
            reasons=reasons,
            warnings=warnings,
            features_read=[],  # risk is state-only in v1
        )


def _lookup(config: MIEConfig, key: str, warnings: list[str]) -> RiskLevel:
    level = config.risk.levels.get(key)
    if level is None:
        # The M0 default YAML always seeds UNKNOWN, but a bespoke config might
        # not. Pick any entry so we never raise inside evaluate().
        first_key = next(iter(config.risk.levels))
        warnings.append(
            f"risk.levels missing {key!r}; using arbitrary fallback {first_key!r}"
        )
        return config.risk.levels[first_key]
    return level


def _to_risk_recommendation(level: RiskLevel) -> RiskRecommendation:
    return RiskRecommendation(
        position_size=PositionSize(level.position_size),
        position_size_fraction=level.position_size_fraction,
        risk_percent=level.risk_percent,
        holding_time=HoldingTime(level.holding_time),
        stop_loss_type=StopLossType(level.stop_loss_type),
        target_type=TargetType(level.target_type),
        max_trades_today=level.max_trades_today,
        allow_reentry=level.allow_reentry,
        allow_pyramiding=level.allow_pyramiding,
        cooldown_minutes=level.cooldown_minutes,
    )


def zeroed_risk(config: MIEConfig) -> RiskRecommendation:
    """Governance-consistent risk recommendation for disallowed snapshots.

    Uses the ``NO_TRADE`` level when present (guaranteed by ``mie_default.yaml``);
    otherwise builds a hand-zeroed recommendation. Either way: no position, no
    trades, no reentry or pyramiding, longest cooldown that still passes
    validation. Called by the engine when ``trade_allowed`` resolves False.
    """
    for candidate in ("NO_TRADE", "UNKNOWN"):
        level = config.risk.levels.get(candidate)
        if level is not None and level.position_size == PositionSize.ZERO.value:
            return _to_risk_recommendation(level)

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
        cooldown_minutes=0,
    )


__all__ = ["RuleRiskRecommender", "zeroed_risk"]
