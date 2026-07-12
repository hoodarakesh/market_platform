"""``ReplayHealthReport`` assembly (§13.2).

``point_in_time_violations``, ``frozen_namespace_violations``, and
``future_leakage_incidents`` are read from counters the run loop
(``ReplayEngine._probe_and_advance``) increments when it catches a
violation — they are non-zero only when something has gone genuinely wrong,
never as a matter of routine data quality. Everything else here (missing
candles, bad rows, degraded snapshots, ...) is a soft signal that feeds the
health score but never fails a replay by itself.

``replay_health_score`` formula (documented per spec's explicit ask):

    if any hard violation counter/list is non-empty: score = 0
    else: score = 100
              - min(30, missing_candles)       # 1 point per missing candle, capped
              - min(30, bad_rows * 2)          # 2 points per bad row, capped
              - min(20, degraded_pct * 20)     # proportional to degraded share, capped
          clamped to [0, 100]
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from mie.contracts import MarketRegime

from ..contracts import ReplayHealthReport

if TYPE_CHECKING:
    from ..context import ReplayContext
    from ..contracts import ReplayTimeline

_COUNTERS_KEY = "_health_counters"
_LEAKAGE_KEY = "_leakage_incidents"
_MISSING_FEATURES_KEY = "_missing_features"


def build_health_report(ctx: ReplayContext, timeline: ReplayTimeline) -> ReplayHealthReport:
    snapshots = timeline.snapshots
    total = len(snapshots)

    unknown_regime = sum(1 for s in snapshots if s.market_regime is MarketRegime.UNKNOWN)
    no_trade = sum(1 for s in snapshots if s.market_regime is MarketRegime.NO_TRADE)
    degraded = sum(1 for s in snapshots if _is_degraded(s))

    counters = ctx.metadata.get(_COUNTERS_KEY, {})
    missing_candles = counters.get("missing_candle", 0)
    bad_rows = counters.get("bad_row", 0)
    holiday_skipped = counters.get("holiday_candles_skipped", 0)
    pit_violations = counters.get("point_in_time_violation", 0)
    frozen_violations = counters.get("frozen_namespace_violation", 0)

    leakage_incidents = list(ctx.metadata.get(_LEAKAGE_KEY, []))
    missing_features = dict(ctx.metadata.get(_MISSING_FEATURES_KEY, {}))

    score = _health_score(
        pit_violations=pit_violations,
        frozen_violations=frozen_violations,
        leakage_incidents=leakage_incidents,
        missing_candles=missing_candles,
        bad_rows=bad_rows,
        degraded=degraded,
        total=total,
    )

    return ReplayHealthReport(
        point_in_time_violations=pit_violations,
        frozen_namespace_violations=frozen_violations,
        future_leakage_incidents=leakage_incidents,
        missing_candles=missing_candles,
        bad_rows=bad_rows,
        holiday_candles_skipped=holiday_skipped,
        unknown_regime_candles=unknown_regime,
        no_trade_candles=no_trade,
        degraded_snapshots=degraded,
        missing_features=missing_features,
        warnings_by_type=_bucket_by_type(ctx.warnings),
        errors_by_type=_bucket_by_type(ctx.errors),
        replay_health_score=score,
    )


def _is_degraded(snapshot) -> bool:
    """MIE's documented degraded-snapshot signature (§5.4): UNKNOWN regime,
    trade_allowed=False, confidence=0, market_quality=0."""
    return (
        snapshot.market_regime is MarketRegime.UNKNOWN
        and snapshot.trade_allowed is False
        and snapshot.confidence == 0
        and snapshot.market_quality == 0
    )


def _bucket_by_type(entries: list[str]) -> dict[str, int]:
    """Entries are formatted ``"<type>: <detail>"``; bucket by the type prefix."""
    buckets: dict[str, int] = {}
    for entry in entries:
        type_key = entry.split(":", 1)[0].strip()
        buckets[type_key] = buckets.get(type_key, 0) + 1
    return buckets


def _health_score(
    *,
    pit_violations: int,
    frozen_violations: int,
    leakage_incidents: list[str],
    missing_candles: int,
    bad_rows: int,
    degraded: int,
    total: int,
) -> int:
    if pit_violations or frozen_violations or leakage_incidents:
        return 0
    degraded_pct = (degraded / total) if total else 0.0
    score = 100
    score -= min(30, missing_candles)
    score -= min(30, bad_rows * 2)
    score -= min(20, int(degraded_pct * 20))
    return max(0, min(100, score))


__all__ = ["build_health_report"]
