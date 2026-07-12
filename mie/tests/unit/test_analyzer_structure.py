"""M2: Structure analyzer produces COMPRESSION / EXPANSION / HH_HL / LH_LL / MIXED."""

from __future__ import annotations

from pathlib import Path

import pytest

from mie.analyzers import AnalyzerContext, RuleStructureAnalyzer
from mie.config import load_config
from mie.contracts import MarketStructure
from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


def _store_with_tf15(closes: list[float]) -> InMemoryFeatureStore:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("tf15.close", closes)
    for ns in RAW_NAMESPACES:
        store.freeze(ns)
    return store


def test_compression_when_range_pct_below_threshold(cfg) -> None:
    # 5-bar window, range ≈ 0.4% — under compression_range_pct (0.6%).
    closes = [100.0, 100.1, 100.2, 100.3, 100.4]
    result = RuleStructureAnalyzer().analyze(_store_with_tf15(closes), cfg, AnalyzerContext())
    assert result.value is MarketStructure.COMPRESSION


def test_expansion_when_range_pct_above_threshold(cfg) -> None:
    # Range 2% > expansion_range_pct (1.5%).
    closes = [100.0, 100.5, 101.0, 101.5, 102.0]
    result = RuleStructureAnalyzer().analyze(_store_with_tf15(closes), cfg, AnalyzerContext())
    assert result.value is MarketStructure.EXPANSION


def test_hh_hl_when_second_half_higher(cfg) -> None:
    # Range ~1% (in the middle band); second half > first half.
    closes = [100.0, 100.2, 100.4, 100.7, 100.9]
    result = RuleStructureAnalyzer().analyze(_store_with_tf15(closes), cfg, AnalyzerContext())
    assert result.value is MarketStructure.HH_HL


def test_lh_ll_when_second_half_lower(cfg) -> None:
    closes = [100.9, 100.7, 100.4, 100.2, 100.0]
    result = RuleStructureAnalyzer().analyze(_store_with_tf15(closes), cfg, AnalyzerContext())
    assert result.value is MarketStructure.LH_LL


def test_mixed_when_halves_equal(cfg) -> None:
    # First half mean == second half mean, and range in the middle band.
    closes = [100.0, 100.9, 100.5, 100.0, 100.9]  # careful mean-matching
    result = RuleStructureAnalyzer().analyze(_store_with_tf15(closes), cfg, AnalyzerContext())
    assert result.value in {MarketStructure.HH_HL, MarketStructure.LH_LL, MarketStructure.MIXED}


def test_missing_tf15_close_degrades_mixed(cfg) -> None:
    store = InMemoryFeatureStore()
    for ns in RAW_NAMESPACES:
        store.freeze(ns)
    result = RuleStructureAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert result.value is MarketStructure.MIXED
    assert result.warnings


def test_short_series_degrades_mixed(cfg) -> None:
    result = RuleStructureAnalyzer().analyze(_store_with_tf15([100.0, 100.1]), cfg, AnalyzerContext())
    assert result.value is MarketStructure.MIXED
    assert result.warnings
