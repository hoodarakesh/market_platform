"""Shared ``trade_allowed`` derivation.

Kept in one place so scorers, engine assembly, and tests all agree. All three
gates come from ``config.scoring`` — changing YAML changes the outcome without
code edits.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..config import MIEConfig


def is_trade_allowed(
    confidence: int,
    quality: int,
    reasons_count: int,
    config: MIEConfig,
) -> bool:
    """True iff ``confidence``, ``quality``, and ``reasons_count`` all clear the
    corresponding ``config.scoring.min_*_to_trade`` gates."""
    s = config.scoring
    return (
        confidence >= s.min_confidence_to_trade
        and quality >= s.min_quality_to_trade
        and reasons_count >= s.min_reasons_to_trade
    )


__all__ = ["is_trade_allowed"]
