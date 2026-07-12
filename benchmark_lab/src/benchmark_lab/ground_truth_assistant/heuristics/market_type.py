"""``market_type`` classification (§Ground Truth Assistant heuristics).

Ordered rules, first match wins. Pure function of already-computed inputs
(gap_pct, trend timestamps, event/expiry flags) — no I/O, no MIE imports.
"""

from __future__ import annotations

from platform_contracts.ground_truth import MarketType


def compute_market_type(
    *,
    has_event: bool,
    gap_pct: float,
    gap_threshold_pct: float,
    reversal: object | None,
    trend_start: object | None,
    trend_move_pct: float | None,
    trend_move_threshold_pct: float,
    is_expiry_weekday: bool,
) -> MarketType:
    if has_event:
        return MarketType.EVENT
    if gap_pct > gap_threshold_pct:
        return MarketType.GAP_UP
    if gap_pct < -gap_threshold_pct:
        return MarketType.GAP_DOWN
    if reversal is not None:
        return MarketType.REVERSAL
    if trend_start is not None and trend_move_pct is not None:
        if trend_move_pct >= trend_move_threshold_pct:
            return MarketType.TREND_UP
        if trend_move_pct <= -trend_move_threshold_pct:
            return MarketType.TREND_DOWN
    if is_expiry_weekday:
        return MarketType.EXPIRY_DRIFT
    return MarketType.RANGE


__all__ = ["compute_market_type"]
