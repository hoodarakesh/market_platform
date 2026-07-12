"""M2: Trend analyzer classifies ADX into STRONG / WEAK / SIDEWAYS from config."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from mie.analyzers import AnalyzerContext, RuleTrendAnalyzer
from mie.config import load_config
from mie.contracts import TrendStrength
from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


def _store_with(adx: float | None, slope: float | None = None) -> InMemoryFeatureStore:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        if adx is not None:
            store.set("hourly.adx", adx)
        if slope is not None:
            store.set("hourly.adx_slope", slope)
    for ns in RAW_NAMESPACES:
        store.freeze(ns)
    return store


@pytest.mark.parametrize(
    "adx, expected",
    [
        (30.0, TrendStrength.STRONG),
        (25.0, TrendStrength.STRONG),
        (24.9, TrendStrength.WEAK),
        (15.0, TrendStrength.WEAK),
        (14.9, TrendStrength.SIDEWAYS),
        (0.0, TrendStrength.SIDEWAYS),
    ],
)
def test_adx_maps_to_expected_bucket(cfg, adx, expected) -> None:
    store = _store_with(adx=adx)
    result = RuleTrendAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert result.value is expected


def test_missing_adx_degrades_sideways(cfg) -> None:
    store = _store_with(adx=None)
    result = RuleTrendAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert result.value is TrendStrength.SIDEWAYS
    assert result.warnings


def test_slope_included_in_reasons_when_present(cfg) -> None:
    store = _store_with(adx=30.0, slope=0.7)
    result = RuleTrendAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert any("adx_slope" in r for r in result.reasons)


def test_boundaries_shift_with_config(cfg, default_config_path: Path, tmp_path: Path) -> None:
    raw = yaml.safe_load(default_config_path.read_text())
    raw["trend"]["adx_weak"] = 30.0
    raw["trend"]["adx_strong"] = 40.0
    strict_path = tmp_path / "strict.yaml"
    strict_path.write_text(yaml.safe_dump(raw))
    strict_cfg = load_config(strict_path)

    store = _store_with(adx=26.0)
    assert RuleTrendAnalyzer().analyze(store, cfg, AnalyzerContext()).value is TrendStrength.STRONG
    assert (
        RuleTrendAnalyzer().analyze(store, strict_cfg, AnalyzerContext()).value
        is TrendStrength.SIDEWAYS
    )
