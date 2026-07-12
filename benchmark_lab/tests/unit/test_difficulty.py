"""Hand-computed reference tests for ``heuristics/difficulty.py``."""

from __future__ import annotations

import pandas as pd
from platform_contracts.ground_truth import Difficulty

from benchmark_lab.ground_truth_assistant.heuristics.difficulty import (
    compute_difficulty,
    max_sustained_adx,
)


def test_max_sustained_adx_rolling_min_then_max() -> None:
    # windows of 3: [10,30,30]->10, [30,30,30]->30, [30,30,10]->10
    # -> max of window-mins = 30
    series = pd.Series([10.0, 30.0, 30.0, 30.0, 10.0])
    assert max_sustained_adx(series, sustained_bars=3) == 30.0


def test_max_sustained_adx_single_spike_not_counted() -> None:
    # a lone 40 surrounded by low values never has 3 consecutive bars >= 40
    series = pd.Series([10.0, 40.0, 10.0, 10.0])
    assert max_sustained_adx(series, sustained_bars=3) == 10.0


def test_max_sustained_adx_short_series_falls_back_to_max() -> None:
    series = pd.Series([12.0, 18.0])  # shorter than sustained_bars
    assert max_sustained_adx(series, sustained_bars=3) == 18.0


def test_max_sustained_adx_empty_series() -> None:
    assert max_sustained_adx(pd.Series(dtype=float), sustained_bars=3) == 0.0


def test_difficulty_easy_at_boundary() -> None:
    series = pd.Series([25.0, 25.0, 25.0])
    difficulty, max_adx = compute_difficulty(
        series, easy_adx_min=25.0, medium_adx_min=15.0, sustained_bars=3
    )
    assert difficulty is Difficulty.EASY
    assert max_adx == 25.0


def test_difficulty_medium() -> None:
    series = pd.Series([18.0, 18.0, 18.0])
    difficulty, _ = compute_difficulty(
        series, easy_adx_min=25.0, medium_adx_min=15.0, sustained_bars=3
    )
    assert difficulty is Difficulty.MEDIUM


def test_difficulty_hard() -> None:
    series = pd.Series([10.0, 10.0, 10.0])
    difficulty, _ = compute_difficulty(
        series, easy_adx_min=25.0, medium_adx_min=15.0, sustained_bars=3
    )
    assert difficulty is Difficulty.HARD
