"""``MarketIntelligenceEngine`` — orchestrates all 8 analytical layers.

Pipeline (§7):

    validate → context → session → trend → volatility → structure
             → regime → transition → confidence → quality → strategy → risk
             → derive trade_allowed → assemble snapshot

Contract:

- Raw namespaces on ``inputs.store`` must be frozen before entry
  (``MIEInputError`` otherwise).
- Writes only to ``session.*`` on the store, and only through the Session
  analyzer's writer context.
- Does NOT write to ``market.*``; callers use ``snapshot_to_features()`` to
  publish.
- Same store snapshot + config + previous_snapshot ⇒ byte-identical
  ``MarketSnapshot`` JSON. No wall-clock reads, no randomness, no set
  iteration in the pipeline.
- Data-shape failures (short series, NaN, missing keys) short-circuit to a
  degraded snapshot — never raise.
"""

from __future__ import annotations

import time as _time
from pathlib import Path
from typing import TYPE_CHECKING

from .analyzers.base import AnalyzerContext, LayerResult
from .config import MIEConfig, load_asset_profile, load_config
from .contracts import (
    Direction,
    MarketBias,
    MarketRegime,
    MarketSnapshot,
    MarketStructure,
    RegimeTransition,
    SessionPhase,
    TrendStrength,
    Volatility,
)
from .recommend.risk import zeroed_risk
from .regime.rules_classifier import (
    CTX_BIAS,
    CTX_CONFIDENCE,
    CTX_DEGRADED,
    CTX_DIRECTION,
    CTX_QUALITY,
    CTX_REGIME,
    CTX_SESSION_PHASE,
    CTX_STRUCTURE,
    CTX_TREND,
    CTX_VOLATILITY,
)
from .scoring.derive import is_trade_allowed
from .trace import EvaluationTrace, LayerTrace
from .validation import validate_store

if TYPE_CHECKING:
    from .analyzers.base import (
        ConfidenceScorer,
        ContextAnalyzer,
        QualityScorer,
        RegimeClassifier,
        RiskRecommender,
        SessionAnalyzer,
        StrategyRecommender,
        StructureAnalyzer,
        TransitionDetector,
        TrendAnalyzer,
        VolatilityAnalyzer,
    )
    from .contracts import AssetProfile, MarketInputs, RiskRecommendation, StrategyScore
    from .interfaces.historical import HistoricalContextProvider
    from .interfaces.option_chain import OptionChainAnalyzer


# ``MarketRegime`` values that force ``trade_allowed=False`` regardless of the
# score gates. UNKNOWN / NO_TRADE / NEWS_EVENT are structural "market says no"
# outcomes; a high confidence in an UNKNOWN regime still shouldn't trade.
_DISALLOWED_REGIMES = frozenset(
    {MarketRegime.UNKNOWN, MarketRegime.NO_TRADE, MarketRegime.NEWS_EVENT}
)


class MarketIntelligenceEngine:
    """Composes MIE's 8 analytical layers behind a single ``evaluate()`` call."""

    def __init__(
        self,
        context_analyzer: ContextAnalyzer,
        session_analyzer: SessionAnalyzer,
        trend_analyzer: TrendAnalyzer,
        volatility_analyzer: VolatilityAnalyzer,
        structure_analyzer: StructureAnalyzer,
        regime_classifier: RegimeClassifier,
        transition_detector: TransitionDetector,
        confidence_scorer: ConfidenceScorer,
        quality_scorer: QualityScorer,
        strategy_recommender: StrategyRecommender,
        risk_recommender: RiskRecommender,
        config: MIEConfig,
        option_chain_analyzer: OptionChainAnalyzer | None = None,
        historical_provider: HistoricalContextProvider | None = None,
    ) -> None:
        self._context = context_analyzer
        self._session = session_analyzer
        self._trend = trend_analyzer
        self._volatility = volatility_analyzer
        self._structure = structure_analyzer
        self._regime = regime_classifier
        self._transition = transition_detector
        self._confidence = confidence_scorer
        self._quality = quality_scorer
        self._strategy = strategy_recommender
        self._risk = risk_recommender
        self._config = config
        self._option_chain = option_chain_analyzer
        self._historical = historical_provider

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def default(
        cls,
        config_path: str | Path,
        asset_profile_path: str | Path,
        strategies_path: str | Path | None = None,
    ) -> MarketIntelligenceEngine:
        """Wire the v1 rule-based analyzers from config paths.

        ``asset_profile_path`` is validated at construction time so a broken
        profile fails here rather than at the first ``evaluate()``. The engine
        itself is asset-agnostic: the profile flows in per call via
        ``MarketInputs``.
        """
        from .analyzers.context import RuleContextAnalyzer
        from .analyzers.session import RuleSessionAnalyzer
        from .analyzers.structure import RuleStructureAnalyzer
        from .analyzers.trend import RuleTrendAnalyzer
        from .analyzers.volatility import RuleVolatilityAnalyzer
        from .recommend import (
            DeclarativeStrategyRecommender,
            RuleRiskRecommender,
            load_strategies,
        )
        from .regime import RuleRegimeClassifier, RuleTransitionDetector
        from .scoring import RuleConfidenceScorer, RuleQualityScorer

        config, _asset = cls._load_configs(config_path, asset_profile_path)
        strategies_path = strategies_path or (Path(config_path).parent / "strategies.yaml")
        strategies = load_strategies(strategies_path)

        return cls(
            context_analyzer=RuleContextAnalyzer(),
            session_analyzer=RuleSessionAnalyzer(),
            trend_analyzer=RuleTrendAnalyzer(),
            volatility_analyzer=RuleVolatilityAnalyzer(),
            structure_analyzer=RuleStructureAnalyzer(),
            regime_classifier=RuleRegimeClassifier(),
            transition_detector=RuleTransitionDetector(),
            confidence_scorer=RuleConfidenceScorer(),
            quality_scorer=RuleQualityScorer(),
            strategy_recommender=DeclarativeStrategyRecommender(strategies),
            risk_recommender=RuleRiskRecommender(),
            config=config,
        )

    # ------------------------------------------------------------------
    # evaluate — the whole pipeline
    # ------------------------------------------------------------------

    def evaluate(self, inputs: MarketInputs) -> MarketSnapshot:
        """Run the pipeline and return the snapshot. Trace is discarded.

        Kept for backward compatibility with pre-M1 callers. New code that
        wants the per-layer trace calls :meth:`evaluate_traced` directly.
        Snapshot is byte-identical to ``evaluate_traced().snapshot``.
        """
        snapshot, _ = self._run_pipeline(inputs)
        return snapshot

    def evaluate_traced(
        self, inputs: MarketInputs
    ) -> tuple[MarketSnapshot, EvaluationTrace]:
        """Run the pipeline and return both the snapshot and the trace.

        The trace records per-layer output, ``features_read``,
        ``contributions``, reasons, warnings, and elapsed_us. Determinism:
        the trace is byte-identical across runs on identical inputs *except*
        for the timing fields — use ``EvaluationTrace.equals_ignoring_timing``
        for content equality.
        """
        return self._run_pipeline(inputs)

    # ------------------------------------------------------------------
    # pipeline body — shared between evaluate() and evaluate_traced()
    # ------------------------------------------------------------------

    def _run_pipeline(
        self, inputs: MarketInputs
    ) -> tuple[MarketSnapshot, EvaluationTrace]:
        cfg = self._config
        previous_regime = (
            inputs.previous_snapshot.market_regime if inputs.previous_snapshot else None
        )
        pipeline_start_ns = _time.monotonic_ns()

        # (1) Validation. Raises MIEInputError on unfrozen raw namespaces;
        # returns a degraded report for short series / NaN / missing keys.
        report = validate_store(inputs.store, cfg)
        reasons = list(report.reasons)
        warnings = list(report.warnings)

        ctx = AnalyzerContext(
            previous_snapshot=inputs.previous_snapshot,
            timestamp=inputs.timestamp,
            asset=inputs.asset,
            values={CTX_DEGRADED: report.degraded},
        )

        layer_traces: list[LayerTrace] = []

        if report.degraded:
            snapshot = self._degraded_snapshot(inputs, previous_regime, reasons, warnings)
            total_us = (_time.monotonic_ns() - pipeline_start_ns) // 1_000
            return snapshot, EvaluationTrace(layers=[], total_elapsed_us=total_us)

        # (2) Layer 1 — Context (bias).
        bias_result = self._run_layer("context", self._context.analyze, inputs.store, cfg, ctx, layer_traces)
        market_bias: MarketBias = bias_result.value
        ctx.values[CTX_BIAS] = market_bias
        reasons.extend(bias_result.reasons)
        warnings.extend(bias_result.warnings)

        # (3) Layer 1.5 — Session. Writes session.* to the store.
        session_result = self._run_layer("session", self._session.analyze, inputs.store, cfg, ctx, layer_traces)
        session_phase: SessionPhase = session_result.value
        ctx.values[CTX_SESSION_PHASE] = session_phase
        reasons.extend(session_result.reasons)
        warnings.extend(session_result.warnings)

        # (4) Layer 2 — Trend.
        trend_result = self._run_layer("trend", self._trend.analyze, inputs.store, cfg, ctx, layer_traces)
        trend_strength: TrendStrength = trend_result.value
        ctx.values[CTX_TREND] = trend_strength
        reasons.extend(trend_result.reasons)
        warnings.extend(trend_result.warnings)

        # (5) Layer 3 — Volatility.
        vol_result = self._run_layer("volatility", self._volatility.analyze, inputs.store, cfg, ctx, layer_traces)
        volatility: Volatility = vol_result.value
        ctx.values[CTX_VOLATILITY] = volatility
        reasons.extend(vol_result.reasons)
        warnings.extend(vol_result.warnings)

        # (6) Layer 4 — Structure.
        struct_result = self._run_layer("structure", self._structure.analyze, inputs.store, cfg, ctx, layer_traces)
        market_structure: MarketStructure = struct_result.value
        ctx.values[CTX_STRUCTURE] = market_structure
        reasons.extend(struct_result.reasons)
        warnings.extend(struct_result.warnings)

        # (7) Layer 5 — Regime.
        regime_result = self._run_layer("regime", self._regime.classify, inputs.store, cfg, ctx, layer_traces)
        market_regime: MarketRegime = regime_result.value
        ctx.values[CTX_REGIME] = market_regime
        reasons.extend(regime_result.reasons)
        warnings.extend(regime_result.warnings)

        # (8) Layer 5b — Transition. Signature differs from the others —
        # ``detect(current, previous, config)`` — so we time it inline.
        transition_start_ns = _time.monotonic_ns()
        transition_result = self._transition.detect(market_regime, previous_regime, cfg)
        transition_elapsed_us = (_time.monotonic_ns() - transition_start_ns) // 1_000
        regime_transition = transition_result.value
        reasons.extend(transition_result.reasons)
        warnings.extend(transition_result.warnings)
        layer_traces.append(_layer_trace("transition", transition_result, transition_elapsed_us))

        # (9) Layer 6a — Confidence.
        conf_result = self._run_layer("confidence", self._confidence.score, inputs.store, cfg, ctx, layer_traces)
        confidence: int = conf_result.value
        ctx.values[CTX_CONFIDENCE] = confidence
        reasons.extend(conf_result.reasons)
        warnings.extend(conf_result.warnings)

        # (10) Layer 6b — Market Quality.
        quality_result = self._run_layer("quality", self._quality.score, inputs.store, cfg, ctx, layer_traces)
        market_quality: int = quality_result.value
        ctx.values[CTX_QUALITY] = market_quality
        reasons.extend(quality_result.reasons)
        warnings.extend(quality_result.warnings)

        # (11) Direction — derived from bias, feeds the strategy filter.
        direction = _derive_direction(market_bias)
        ctx.values[CTX_DIRECTION] = direction

        # (12) Layer 7 — Strategy recommendation.
        strat_result = self._run_layer("strategy", self._strategy.recommend, inputs.store, cfg, ctx, layer_traces)
        strategies: list[StrategyScore] = strat_result.value
        reasons.extend(strat_result.reasons)
        warnings.extend(strat_result.warnings)

        # (13) Layer 8 — Risk.
        risk_result = self._run_layer("risk", self._risk.recommend, inputs.store, cfg, ctx, layer_traces)
        risk: RiskRecommendation = risk_result.value
        reasons.extend(risk_result.reasons)
        warnings.extend(risk_result.warnings)

        # (14) Compute trade_allowed. Structural blocks (UNKNOWN / NO_TRADE /
        # NEWS_EVENT) override the score gates: no matter how confident we are
        # in a NEWS_EVENT reading, we don't trade it.
        if market_regime in _DISALLOWED_REGIMES:
            trade_allowed = False
        else:
            trade_allowed = is_trade_allowed(
                confidence=confidence,
                quality=market_quality,
                reasons_count=len(reasons),
                config=cfg,
            )

        # (15) Zeroing rules for disallowed snapshots (§10).
        if not trade_allowed:
            strategies = []
            direction = Direction.NONE
            risk = zeroed_risk(cfg)

        snapshot = MarketSnapshot(
            snapshot_id=inputs.snapshot_id,
            sequence=inputs.sequence,
            session_id=inputs.session_id,
            timestamp=inputs.timestamp,
            asset=inputs.asset,
            market_bias=market_bias,
            session_phase=session_phase,
            market_regime=market_regime,
            previous_regime=previous_regime,
            regime_transition=regime_transition,
            trend_strength=trend_strength,
            volatility=volatility,
            market_structure=market_structure,
            confidence=confidence,
            market_quality=market_quality,
            trade_allowed=trade_allowed,
            recommended_direction=direction,
            recommended_strategies=strategies,
            risk=risk,
            reasons=reasons,
            warnings=warnings,
        )

        total_us = (_time.monotonic_ns() - pipeline_start_ns) // 1_000
        trace = EvaluationTrace(layers=layer_traces, total_elapsed_us=total_us)
        return snapshot, trace

    def _run_layer(
        self,
        name: str,
        fn,
        store,
        cfg,
        ctx,
        layer_traces: list[LayerTrace],
    ) -> LayerResult:
        """Time an analyzer call, append its ``LayerTrace``, return the result."""
        start_ns = _time.monotonic_ns()
        result = fn(store, cfg, ctx)
        elapsed_us = (_time.monotonic_ns() - start_ns) // 1_000
        layer_traces.append(_layer_trace(name, result, elapsed_us))
        return result

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    def _degraded_snapshot(
        self,
        inputs: MarketInputs,
        previous_regime: MarketRegime | None,
        reasons: list[str],
        warnings: list[str],
    ) -> MarketSnapshot:
        # When we degrade, the "regime" is effectively UNKNOWN; if we had a
        # previous snapshot, the transition is UNKNOWN (both-sides-known
        # transitions require actual regime detection).
        transition = (
            RegimeTransition.UNKNOWN if previous_regime is not None else RegimeTransition.NONE
        )
        return MarketSnapshot(
            snapshot_id=inputs.snapshot_id,
            sequence=inputs.sequence,
            session_id=inputs.session_id,
            timestamp=inputs.timestamp,
            asset=inputs.asset,
            market_bias=MarketBias.NEUTRAL,
            session_phase=SessionPhase.POST_CLOSE,
            market_regime=MarketRegime.UNKNOWN,
            previous_regime=previous_regime,
            regime_transition=transition,
            trend_strength=TrendStrength.SIDEWAYS,
            volatility=Volatility.NORMAL,
            market_structure=MarketStructure.MIXED,
            confidence=0,
            market_quality=0,
            trade_allowed=False,
            recommended_direction=Direction.NONE,
            recommended_strategies=[],
            risk=zeroed_risk(self._config),
            reasons=reasons,
            warnings=warnings,
        )

    @staticmethod
    def _load_configs(
        config_path: str | Path, asset_profile_path: str | Path
    ) -> tuple[MIEConfig, AssetProfile]:
        return load_config(config_path), load_asset_profile(asset_profile_path)


def _layer_trace(name: str, result: LayerResult, elapsed_us: int) -> LayerTrace:
    """Convert a ``LayerResult`` into a serializable ``LayerTrace``."""
    return LayerTrace(
        layer=name,
        output=_output_dict(result.value),
        features_read=list(result.features_read),
        contributions=dict(result.contributions),
        reasons=list(result.reasons),
        warnings=list(result.warnings),
        elapsed_us=elapsed_us,
    )


def _output_dict(value):
    """Serialize a layer's primary output for storage in ``LayerTrace.output``.

    Enums → ``.value``; lists of ``StrategyScore`` → count + top names;
    frozen pydantic models (Risk) → ``model_dump()``; scalars pass through.
    """
    from enum import Enum

    from pydantic import BaseModel

    if isinstance(value, Enum):
        return {"value": value.value}
    if isinstance(value, BaseModel):
        return {"value": value.model_dump(mode="json")}
    if isinstance(value, list):
        # StrategyScore lists carry structured data; capture names + top score.
        if value and isinstance(value[0], BaseModel):
            return {
                "count": len(value),
                "top": [
                    {"strategy": getattr(v, "strategy", None), "score": getattr(v, "score", None)}
                    for v in value[:3]
                ],
            }
        return {"count": len(value), "sample": value[:3]}
    return {"value": value}


def _derive_direction(bias: MarketBias) -> Direction:
    if bias is MarketBias.BULLISH:
        return Direction.LONG_FAVOURABLE
    if bias is MarketBias.BEARISH:
        return Direction.SHORT_FAVOURABLE
    return Direction.NONE


__all__ = ["MarketIntelligenceEngine"]
