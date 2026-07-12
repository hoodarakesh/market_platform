"""M2 acceptance: analyzers write only to their own namespace (store-level check).

Read-only analyzers (Context, Trend, Volatility, Structure) must not write
anything. The Session analyzer is the only one permitted to write, and only
under ``session.*``.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from mie.analyzers import (
    AnalyzerContext,
    RuleContextAnalyzer,
    RuleSessionAnalyzer,
    RuleStructureAnalyzer,
    RuleTrendAnalyzer,
    RuleVolatilityAnalyzer,
)
from mie.config import load_config
from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


def _hydrated_store() -> InMemoryFeatureStore:
    """Enough data for every analyzer to succeed without warnings."""
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", [100.0 + i * 0.04 for i in range(60)])
        store.set("hourly.close", 105.0)
        store.set("hourly.adx", 22.0)
        store.set("hourly.adx_slope", 0.3)
        store.set("hourly.atr", 0.8)
        store.set("tf15.close", [100.0, 100.5, 101.0, 101.5, 102.0])
    for ns in RAW_NAMESPACES:
        store.freeze(ns)
    return store


@pytest.mark.parametrize(
    "analyzer_cls",
    [RuleContextAnalyzer, RuleTrendAnalyzer, RuleVolatilityAnalyzer, RuleStructureAnalyzer],
    ids=lambda c: c.__name__,
)
def test_readonly_analyzers_write_nothing(cfg, nifty_profile, analyzer_cls) -> None:
    store = _hydrated_store()
    keys_before = set(store.keys())
    analyzer_cls().analyze(
        store,
        cfg,
        AnalyzerContext(timestamp=datetime(2026, 1, 7, 11, 0, tzinfo=IST), asset=nifty_profile),
    )
    keys_after = set(store.keys())
    assert keys_before == keys_after, (
        f"{analyzer_cls.__name__} wrote to the store: added {keys_after - keys_before}"
    )


def test_session_writes_only_session_prefix(cfg, nifty_profile) -> None:
    store = _hydrated_store()
    keys_before = set(store.keys())
    RuleSessionAnalyzer().analyze(
        store,
        cfg,
        AnalyzerContext(timestamp=datetime(2026, 1, 7, 11, 0, tzinfo=IST), asset=nifty_profile),
    )
    added = set(store.keys()) - keys_before
    assert added
    assert all(k.startswith("session.") for k in added), added
