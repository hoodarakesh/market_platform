"""M2: Volatility analyzer buckets ATR% against config-driven thresholds."""

from __future__ import annotations

from pathlib import Path

import pytest

from mie.analyzers import AnalyzerContext, RuleVolatilityAnalyzer
from mie.config import load_config
from mie.contracts import Volatility
from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


def _store_with(atr: float | None, price: float | None) -> InMemoryFeatureStore:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        if atr is not None:
            store.set("hourly.atr", atr)
        if price is not None:
            store.set("hourly.close", price)
    for ns in RAW_NAMESPACES:
        store.freeze(ns)
    return store


@pytest.mark.parametrize(
    "atr_pct, expected",
    [
        (0.2, Volatility.LOW),        # < 0.4
        (0.7, Volatility.NORMAL),     # in [0.4, 1.0)
        (1.5, Volatility.HIGH),       # in [1.0, 1.8)
        (2.5, Volatility.EXPLOSIVE),  # >= 1.8
    ],
)
def test_atr_pct_maps_to_bucket(cfg, atr_pct: float, expected: Volatility) -> None:
    price = 100.0
    atr = atr_pct * price / 100.0
    store = _store_with(atr=atr, price=price)
    result = RuleVolatilityAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert result.value is expected


def test_missing_atr_degrades_normal(cfg) -> None:
    store = _store_with(atr=None, price=100.0)
    result = RuleVolatilityAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert result.value is Volatility.NORMAL
    assert result.warnings


def test_zero_price_degrades_normal(cfg) -> None:
    store = _store_with(atr=1.0, price=0.0)
    result = RuleVolatilityAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert result.value is Volatility.NORMAL
    assert result.warnings
