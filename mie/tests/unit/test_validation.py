"""M1 acceptance: validation raises only for unfrozen raw namespaces; every
data-shape failure mode produces a degraded ``ValidationReport`` (never an
exception)."""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import pytest

from mie import validate_store
from mie.config import load_config
from mie.errors import MIEInputError
from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)
from tests.fixtures.builder import build_store_from_yaml

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


@pytest.fixture
def healthy_store() -> InMemoryFeatureStore:
    return build_store_from_yaml(FIXTURES / "trend_up_day.yaml")


# ---------------------------------------------------------------------------
# Freeze precondition (raises)
# ---------------------------------------------------------------------------


def test_unfrozen_raw_namespace_raises(cfg) -> None:
    store = InMemoryFeatureStore()  # nothing frozen
    with pytest.raises(MIEInputError, match="frozen"):
        validate_store(store, cfg)


def test_partial_freeze_still_raises(cfg) -> None:
    store = InMemoryFeatureStore()
    for ns in list(RAW_NAMESPACES)[:-1]:
        store.freeze(ns)
    with pytest.raises(MIEInputError, match="frozen"):
        validate_store(store, cfg)


# ---------------------------------------------------------------------------
# Degradation (does NOT raise)
# ---------------------------------------------------------------------------


def test_healthy_store_not_degraded(healthy_store, cfg) -> None:
    report = validate_store(healthy_store, cfg)
    assert report.degraded is False
    assert report.reasons == []


def test_short_daily_series_degrades(cfg) -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", [100.0, 101.0, 102.0])  # way below 210
        store.set("hourly.close", list(range(1, 100)))
        store.set("tf15.close", list(range(1, 100)))
        store.set("tf5.close", list(range(1, 100)))
    for ns in RAW_NAMESPACES:
        store.freeze(ns)

    report = validate_store(store, cfg)
    assert report.degraded is True
    assert any("daily series too short" in r for r in report.reasons)


def test_missing_required_key_degrades(cfg) -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        # No `hourly.close` at all.
        store.set("daily.close", list(range(220)))
        store.set("tf15.close", list(range(50)))
        store.set("tf5.close", list(range(50)))
    for ns in RAW_NAMESPACES:
        store.freeze(ns)

    report = validate_store(store, cfg)
    assert report.degraded is True
    assert any("'hourly.close' missing" in r for r in report.reasons)


def test_nan_last_value_degrades(cfg) -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        daily = list(range(220))
        daily[-1] = math.nan
        store.set("daily.close", pd.Series(daily))
        store.set("hourly.close", list(range(1, 100)))
        store.set("tf15.close", list(range(1, 50)))
        store.set("tf5.close", list(range(1, 50)))
    for ns in RAW_NAMESPACES:
        store.freeze(ns)

    report = validate_store(store, cfg)
    assert report.degraded is True
    assert any("NaN" in r for r in report.reasons)


def test_multiple_failures_all_reported(cfg) -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", [1, 2, 3])  # too short
        store.set("hourly.close", [1, 2, 3])  # too short
        # tf15.close missing entirely
        store.set("tf5.close", [1, 2, 3])  # too short
    for ns in RAW_NAMESPACES:
        store.freeze(ns)

    report = validate_store(store, cfg)
    assert report.degraded is True
    # Each timeframe produces its own reason string.
    joined = "\n".join(report.reasons)
    for tf in ("daily", "hourly", "tf15", "tf5"):
        assert tf in joined
