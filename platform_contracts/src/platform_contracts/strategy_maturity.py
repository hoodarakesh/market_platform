"""``StrategyMaturity`` — the lifecycle stage of a strategy (§Deliverables 1).

Not consumed by anything in this package. Shipped now so the Strategy
Research Lab (PR-4) doesn't need a later refactor to introduce it.
"""

from __future__ import annotations

from enum import Enum


class StrategyMaturity(str, Enum):
    EXPERIMENTAL = "EXPERIMENTAL"
    RESEARCH_VALIDATED = "RESEARCH_VALIDATED"
    REPLAY_VALIDATED = "REPLAY_VALIDATED"
    PAPER_APPROVED = "PAPER_APPROVED"
    LIVE_APPROVED = "LIVE_APPROVED"
    RETIRED = "RETIRED"


__all__ = ["StrategyMaturity"]
