"""``snapshot_to_features`` — pure MarketSnapshot → market.* mapping (§10).

Callers use this to publish MIE outputs into the store *after* ``evaluate()``.
This is the only writer to ``market.*``. ``evaluate()`` itself never touches
that namespace, which keeps it deterministic and side-effect-free.
"""

from __future__ import annotations

from typing import Any

from ..contracts import MarketSnapshot


def snapshot_to_features(snapshot: MarketSnapshot) -> dict[str, Any]:
    """Return the exact ``market.*`` key set documented in §10.

    Pure function: no store side effects, no I/O. Callers apply the result via
    ``store.set_many(snapshot_to_features(snap))``.
    """
    return {
        "market.bias": snapshot.market_bias.value,
        "market.session_phase": snapshot.session_phase.value,
        "market.regime": snapshot.market_regime.value,
        "market.previous_regime": (
            snapshot.previous_regime.value if snapshot.previous_regime is not None else None
        ),
        "market.regime_transition": snapshot.regime_transition.value,
        "market.trend_strength": snapshot.trend_strength.value,
        "market.volatility": snapshot.volatility.value,
        "market.structure": snapshot.market_structure.value,
        "market.confidence": snapshot.confidence,
        "market.quality": snapshot.market_quality,
        "market.trade_allowed": snapshot.trade_allowed,
        "market.direction": snapshot.recommended_direction.value,
    }


__all__ = ["snapshot_to_features"]
