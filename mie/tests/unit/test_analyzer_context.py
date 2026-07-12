"""M2: Context analyzer produces each MarketBias value and degrades on missing data."""

from __future__ import annotations

from pathlib import Path

import pytest

from mie.analyzers import AnalyzerContext, RuleContextAnalyzer
from mie.config import load_config
from mie.contracts import MarketBias
from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


def _store_with_daily(closes: list[float]) -> InMemoryFeatureStore:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", closes)
    for ns in RAW_NAMESPACES:
        store.freeze(ns)
    return store


def test_bullish_when_slope_exceeds_threshold(cfg) -> None:
    # 50-bar lookback, +2% climb (well over the 0.05% threshold).
    closes = [100.0 + i * 0.04 for i in range(51)]
    store = _store_with_daily(closes)
    result = RuleContextAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert result.value is MarketBias.BULLISH
    assert any("BULLISH" in r for r in result.reasons)


def test_bearish_when_slope_falls_below_threshold(cfg) -> None:
    closes = [100.0 - i * 0.04 for i in range(51)]
    store = _store_with_daily(closes)
    result = RuleContextAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert result.value is MarketBias.BEARISH


def test_neutral_when_slope_inside_band(cfg) -> None:
    # A flat line: last 51 values all 100.0 → 0% slope, safely inside +/- 0.05%.
    closes = [100.0] * 51
    store = _store_with_daily(closes)
    result = RuleContextAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert result.value is MarketBias.NEUTRAL


def test_missing_daily_close_degrades_neutral(cfg) -> None:
    store = InMemoryFeatureStore()
    for ns in RAW_NAMESPACES:
        store.freeze(ns)
    result = RuleContextAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert result.value is MarketBias.NEUTRAL
    assert result.warnings
    assert any("missing" in w for w in result.warnings)


def test_short_series_degrades_neutral(cfg) -> None:
    # Fewer bars than either lookback.
    store = _store_with_daily([100.0, 100.5, 101.0])
    result = RuleContextAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert result.value is MarketBias.NEUTRAL
    assert any("only 3 bars" in w for w in result.warnings)


def test_bias_shifts_when_config_changes(cfg, default_config_path: Path, tmp_path: Path) -> None:
    """A config change must move BULLISH results to NEUTRAL without touching code."""
    import yaml

    raw = yaml.safe_load(default_config_path.read_text())
    raw["context"]["bias_min_slope_pct"] = 10.0  # raise the bar
    strict_path = tmp_path / "strict.yaml"
    strict_path.write_text(yaml.safe_dump(raw))
    strict_cfg = load_config(strict_path)

    closes = [100.0 + i * 0.04 for i in range(51)]  # ~2% climb
    store = _store_with_daily(closes)

    assert RuleContextAnalyzer().analyze(store, cfg, AnalyzerContext()).value is MarketBias.BULLISH
    assert (
        RuleContextAnalyzer().analyze(store, strict_cfg, AnalyzerContext()).value
        is MarketBias.NEUTRAL
    )
