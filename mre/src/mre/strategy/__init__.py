"""Strategy hook — Protocol only. No strategy implementations live here.

Strategy identity comes from ``mie/config/strategies.yaml``. This module
holds the ``StrategyPlugin`` Protocol that the ReplayEngine calls on each
candle if the caller wires one in.
"""

from .protocol import StrategyPlugin

__all__ = ["StrategyPlugin"]
