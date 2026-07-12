"""Pure, causal indicator functions. stdlib + numpy + pandas only.

Every function here reads only ``iloc[<=i]`` to produce ``iloc[i]`` — the
leakage-safety property comes from using pandas' trailing-only ``ewm`` /
``rolling`` primitives correctly (no ``center=True``, no negative shifts).
"""

from .momentum import rsi
from .moving_average import ema
from .range_stats import range_pct, range_pct_avg
from .trend_strength import adx
from .volatility import atr
from .volume_price import vwap, vwap_cross_count

__all__ = [
    "ema",
    "atr",
    "adx",
    "rsi",
    "vwap",
    "vwap_cross_count",
    "range_pct",
    "range_pct_avg",
]
