"""CONTINUOUS mode — replay across a date range (§22 M7).

A single ``ReplayEngine`` is scoped to one ``ReplayConfig.session_date``, so
continuous mode drives one fresh engine per date rather than reusing one
across dates: each date gets its own ``ReplayContext``/``ReplayTimeline``
(and its own manifest, since ``config_hash`` legitimately differs per date),
which is simpler and more auditable than teaching ``ReplayEngine`` to reset
mid-config. ``repository``/``feature_builder``/``mie_engine`` are stateless
per call and safe to share across every date's engine.

Holiday dates still get an entry in ``session_results`` — ``run_full_session``
already handles them (empty timeline, ``holiday_candles_skipped`` bumped) —
but are skipped for knowledge: ``ReplayKnowledge.dominant_regime`` and
``.dominant_session_phase`` are required fields with no sensible value for
zero candles, so ``build_knowledge`` returns ``None`` and that date is
simply absent from ``ContinuousReplayResult.knowledge``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import ReplayConfig, ReplayKnowledge, ReplayResult, ReplaySummary
from ..report.knowledge import build_knowledge
from .replay_engine import ReplayEngine

if TYPE_CHECKING:
    from mie import MarketIntelligenceEngine

    from ..config import KnowledgeConfig
    from ..feature_builder.protocol import CandleSource, FeatureBuilder
    from ..strategy.protocol import StrategyPlugin


class ContinuousReplayResult(BaseModel):
    """One ``ReplayResult`` per date in the range, knowledge for the dates
    that had candles, and a summary combined across the whole range."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    replay_id: str = Field(min_length=1)
    instrument: str = Field(min_length=1)
    session_dates: list[date] = Field(default_factory=list)
    session_results: list[ReplayResult] = Field(default_factory=list)
    knowledge: list[ReplayKnowledge] = Field(default_factory=list)
    combined_summary: ReplaySummary = Field(default_factory=ReplaySummary)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def run_continuous(
    config_template: ReplayConfig,
    session_dates: list[date],
    repository: CandleSource,
    feature_builder: FeatureBuilder,
    mie_engine: MarketIntelligenceEngine,
    database_path: str | Path,
    knowledge_config: KnowledgeConfig,
    strategy: StrategyPlugin | None = None,
    strategies_config_path: str | Path | None = None,
) -> ContinuousReplayResult:
    """Run one full-session replay per date in ``session_dates``, in order.

    ``config_template.session_date`` is ignored — each date gets its own
    config (same everything else, a derived ``replay_id``) so the manifest
    and result are attributable to that specific date.
    """
    session_results: list[ReplayResult] = []
    knowledge: list[ReplayKnowledge] = []
    errors: list[str] = []
    warnings: list[str] = []

    for session_date in session_dates:
        cfg = config_template.model_copy(
            update={
                "session_date": session_date,
                "replay_id": f"{config_template.replay_id}-{session_date.isoformat()}",
            }
        )
        engine = ReplayEngine(
            config=cfg,
            repository=repository,
            feature_builder=feature_builder,
            mie_engine=mie_engine,
            database_path=database_path,
            strategy=strategy,
            strategies_config_path=strategies_config_path,
        )
        result = engine.run_full_session()
        session_results.append(result)
        errors.extend(result.errors)
        warnings.extend(result.warnings)

        if cfg.knowledge_enabled:
            session_knowledge = build_knowledge(
                replay_id=cfg.replay_id,
                session_id=cfg.session_id,
                instrument=cfg.instrument,
                session_date=session_date,
                timeline=result.timeline,
                config=knowledge_config,
            )
            if session_knowledge is not None:
                knowledge.append(session_knowledge)

    return ContinuousReplayResult(
        replay_id=config_template.replay_id,
        instrument=config_template.instrument,
        session_dates=list(session_dates),
        session_results=session_results,
        knowledge=knowledge,
        combined_summary=_combine_summaries(config_template.instrument, session_results),
        errors=errors,
        warnings=warnings,
    )


def _combine_summaries(instrument: str, results: list[ReplayResult]) -> ReplaySummary:
    """Aggregate each session's ``ReplaySummary`` into one across the range.

    Candle counts sum directly; rate/average fields are weighted by each
    session's ``total_candles`` so a full 375-candle day counts for more
    than, say, a partial or truncated one. Sessions with zero candles
    (holidays) drop out entirely rather than diluting the averages.
    """
    summaries = [r.summary for r in results if r.summary.total_candles > 0]
    total = sum(s.total_candles for s in summaries)
    if total == 0:
        return ReplaySummary(instrument=instrument)

    def _weighted(attr: str) -> float:
        return sum(getattr(s, attr) * s.total_candles for s in summaries) / total

    strategy_weight: dict[str, float] = {}
    for s in summaries:
        if s.top_recommended_strategy is not None:
            strategy_weight[s.top_recommended_strategy] = (
                strategy_weight.get(s.top_recommended_strategy, 0.0)
                + s.top_strategy_share_pct * s.total_candles
            )
    top_strategy = max(strategy_weight, key=strategy_weight.get) if strategy_weight else None

    return ReplaySummary(
        instrument=instrument,
        total_candles=total,
        trend_up_candles=sum(s.trend_up_candles for s in summaries),
        trend_down_candles=sum(s.trend_down_candles for s in summaries),
        range_candles=sum(s.range_candles for s in summaries),
        other_candles=sum(s.other_candles for s in summaries),
        regime_changes=sum(s.regime_changes for s in summaries),
        transitions_detected=sum(s.transitions_detected for s in summaries),
        avg_confidence=_weighted("avg_confidence"),
        max_confidence=max(s.max_confidence for s in summaries),
        min_confidence=min(s.min_confidence for s in summaries),
        avg_quality=_weighted("avg_quality"),
        trade_allowed_pct=_weighted("trade_allowed_pct"),
        no_trade_pct=_weighted("no_trade_pct"),
        top_recommended_strategy=top_strategy,
        top_strategy_share_pct=(strategy_weight[top_strategy] / total) if top_strategy else 0.0,
    )


__all__ = ["ContinuousReplayResult", "run_continuous"]
