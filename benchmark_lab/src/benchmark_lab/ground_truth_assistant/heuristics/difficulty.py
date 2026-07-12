"""``difficulty`` classification from max sustained ADX (§Ground Truth
Assistant heuristics).

"Sustained" = held for at least ``sustained_bars`` consecutive tf15 bars.
The max ADX value ``V`` such that some window of ``sustained_bars``
consecutive bars are *all* ``>= V`` is exactly a rolling-minimum-then-max:
for each window, its "sustained level" is the window's minimum; the best
such level across all windows is the max of those minimums.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from platform_contracts.ground_truth import Difficulty

if TYPE_CHECKING:
    import pandas as pd


def max_sustained_adx(adx_series: pd.Series, *, sustained_bars: int) -> float:
    if adx_series.empty:
        return 0.0
    if len(adx_series) < sustained_bars:
        return float(adx_series.max())
    rolling_min = adx_series.rolling(window=sustained_bars).min()
    return float(rolling_min.max())


def compute_difficulty(
    adx_series: pd.Series,
    *,
    easy_adx_min: float,
    medium_adx_min: float,
    sustained_bars: int,
) -> tuple[Difficulty, float]:
    """Returns ``(difficulty, max_sustained_adx)`` — the value is surfaced
    too so the caller can cite it in ``_reasoning``."""
    max_adx = max_sustained_adx(adx_series, sustained_bars=sustained_bars)
    if max_adx >= easy_adx_min:
        return Difficulty.EASY, max_adx
    if max_adx >= medium_adx_min:
        return Difficulty.MEDIUM, max_adx
    return Difficulty.HARD, max_adx


__all__ = ["compute_difficulty", "max_sustained_adx"]
