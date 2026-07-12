"""Per-candle pipeline (§8).

``process_candle`` is the single function both SINGLE_CANDLE and STEP modes
drive: build a fresh frozen store for ``t``, run MIE, optionally publish
``market.*``, optionally invoke a strategy hook, advance ``ctx``. Every
stage is benchmarked; the store is never reused across candles.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from mie import NamespaceOwner, snapshot_to_features
from mie.contracts import MarketInputs

from ..context import ReplayContext
from ..contracts import DecisionTrace, ReplayConfig
from . import benchmarks

if TYPE_CHECKING:
    from mie import MarketIntelligenceEngine
    from mie.contracts import MarketSnapshot

    from ..feature_builder.protocol import CandleSource, FeatureBuilder
    from ..strategy.protocol import StrategyPlugin


def deterministic_id(instrument: str, t: datetime) -> str:
    """``snapshot_id`` derived purely from ``(instrument, timestamp)``.

    Never ``uuid4()``, never wall-clock derived — the spec's non-negotiable
    (§8, §CLAUDE.md "Contract discipline"). Same inputs always produce the
    same id, which is what lets two replay runs be compared byte-for-byte.
    """
    if not instrument:
        raise ValueError("instrument must be non-empty")
    return f"{instrument}-{t.isoformat()}"


def process_candle(
    t: datetime,
    cfg: ReplayConfig,
    ctx: ReplayContext,
    repository: CandleSource,
    feature_builder: FeatureBuilder,
    mie_engine: MarketIntelligenceEngine,
    strategy: StrategyPlugin | None = None,
) -> tuple[MarketSnapshot, DecisionTrace | None]:
    """Run one candle through Feature Builder -> MIE -> (publish) -> (strategy).

    Returns ``(snapshot, trace)``. ``trace`` is ``None`` when
    ``cfg.trace_enabled`` is False — no MIE tracing runs in that case
    (§12.3), just the plain ``evaluate()`` path.
    """
    with benchmarks.stage(ctx, "feature_build"):
        store = feature_builder.build(cfg.instrument, t, repository)

    inputs = MarketInputs(
        snapshot_id=deterministic_id(cfg.instrument, t),
        sequence=ctx.sequence,
        session_id=ctx.session_id,
        timestamp=t,
        asset=cfg.asset_profile,
        store=store,
        previous_snapshot=ctx.previous_snapshot,
    )

    decision_trace: DecisionTrace | None = None
    if cfg.trace_enabled:
        with benchmarks.stage(ctx, "mie_evaluate"):
            snapshot, evaluation_trace = mie_engine.evaluate_traced(inputs)
        decision_trace = DecisionTrace(
            snapshot_id=snapshot.snapshot_id,
            timestamp=snapshot.timestamp,
            evaluation=evaluation_trace,
        )
    else:
        with benchmarks.stage(ctx, "mie_evaluate"):
            snapshot = mie_engine.evaluate(inputs)

    if cfg.publish_market_features:
        with benchmarks.stage(ctx, "publish"), store.as_writer(NamespaceOwner.MIE_PUBLISH):
            store.set_many(snapshot_to_features(snapshot))

    with benchmarks.stage(ctx, "strategy"):
        if strategy is not None:
            strategy.on_snapshot(snapshot, cfg, ctx)

    ctx.previous_snapshot = snapshot
    ctx.previous_store = store if cfg.store_stores else None
    ctx.current_time = t
    ctx.sequence += 1

    return snapshot, decision_trace


__all__ = ["deterministic_id", "process_candle"]
