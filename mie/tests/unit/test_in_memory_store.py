"""M1 acceptance: in-memory store enforces ownership + freeze; snapshot is independent; JSON round-trips."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from mie.errors import (
    NamespaceFrozenError,
    NamespaceOwnershipError,
    UnknownNamespaceError,
)
from mie.feature_store import InMemoryFeatureStore, NamespaceOwner

# ---------------------------------------------------------------------------
# Ownership
# ---------------------------------------------------------------------------


def test_write_without_active_writer_raises() -> None:
    store = InMemoryFeatureStore()
    with pytest.raises(NamespaceOwnershipError, match="no active writer"):
        store.set("daily.close", 100.0)


def test_writer_can_only_write_owned_namespace() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.MIE_SESSION):
        # Session writer may write session.*
        store.set("session.phase", "TREND_HOURS")
        # ...but not daily.*, which is owned by the Feature Builder.
        with pytest.raises(NamespaceOwnershipError, match="MIE_SESSION"):
            store.set("daily.close", 100.0)


def test_feature_builder_can_write_any_raw_namespace() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", 100.0)
        store.set("hourly.close", 100.5)
        store.set("external.vix", 15.0)
        store.set("option_chain.max_pain", 24000)
    assert store.get("daily.close") == 100.0
    assert store.get("external.vix") == 15.0


def test_unknown_namespace_rejected() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER), pytest.raises(UnknownNamespaceError):
        store.set("mystery.foo", 1)


def test_nested_writer_same_owner_ok() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
            store.set("daily.close", 1.0)
        # Still writable after inner context exits.
        store.set("daily.open", 0.9)
    assert store.get("daily.close") == 1.0


def test_nested_writer_conflict_rejected() -> None:
    store = InMemoryFeatureStore()
    with (
        store.as_writer(NamespaceOwner.FEATURE_BUILDER),
        pytest.raises(NamespaceOwnershipError, match="already active"),
        store.as_writer(NamespaceOwner.MIE_SESSION),
    ):
        pass  # pragma: no cover


# ---------------------------------------------------------------------------
# Freeze
# ---------------------------------------------------------------------------


def test_freeze_blocks_writes() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", 100.0)
    store.freeze("daily")

    assert store.is_frozen("daily")
    with (
        store.as_writer(NamespaceOwner.FEATURE_BUILDER),
        pytest.raises(NamespaceFrozenError, match="daily"),
    ):
        store.set("daily.close", 999.0)


def test_freeze_is_idempotent() -> None:
    store = InMemoryFeatureStore()
    store.freeze("session")
    store.freeze("session")  # no raise
    assert store.is_frozen("session")


def test_freeze_unknown_namespace_rejected() -> None:
    store = InMemoryFeatureStore()
    with pytest.raises(UnknownNamespaceError):
        store.freeze("mystery")


def test_set_many_atomic_on_ownership_failure() -> None:
    """Batch writes reject before mutating so a partial store never appears."""
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.MIE_SESSION), pytest.raises(NamespaceOwnershipError):
        store.set_many({"session.phase": "OPENING", "daily.close": 100.0})
    # Neither key should have landed.
    assert not store.exists("session.phase")
    assert not store.exists("daily.close")


# ---------------------------------------------------------------------------
# Read / series behavior
# ---------------------------------------------------------------------------


def test_get_returns_none_for_missing_key() -> None:
    store = InMemoryFeatureStore()
    assert store.get("daily.close") is None
    assert not store.exists("daily.close")


def test_get_on_series_returns_last_value() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", [100.0, 101.0, 102.0, 103.0])
    assert store.get("daily.close") == 103.0


def test_get_series_returns_tail() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", [100.0, 101.0, 102.0, 103.0, 104.0])
    tail = store.get_series("daily.close", 3)
    assert list(tail) == [102.0, 103.0, 104.0]


def test_get_series_of_shorter_returns_full() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", [100.0, 101.0])
    tail = store.get_series("daily.close", 5)
    assert list(tail) == [100.0, 101.0]


def test_get_series_on_scalar_raises() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("external.vix", 15.5)
    with pytest.raises(TypeError, match="scalar, not a series"):
        store.get_series("external.vix", 5)


def test_get_series_zero_n_rejected() -> None:
    store = InMemoryFeatureStore()
    with pytest.raises(ValueError, match="positive"):
        store.get_series("daily.close", 0)


def test_group_returns_namespace_slice() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("external.vix", 15.0)
        store.set("external.pcr", 1.1)
        store.set("daily.close", 100.0)
    ext = store.group("external")
    assert set(ext.keys()) == {"vix", "pcr"}


def test_group_unknown_namespace_rejected() -> None:
    store = InMemoryFeatureStore()
    with pytest.raises(UnknownNamespaceError):
        store.group("mystery")


def test_keys_sorted() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", 1)
        store.set("external.vix", 2)
    assert store.keys() == ["daily.close", "external.vix"]


# ---------------------------------------------------------------------------
# Snapshot independence
# ---------------------------------------------------------------------------


def test_snapshot_deep_independence() -> None:
    original = InMemoryFeatureStore()
    with original.as_writer(NamespaceOwner.FEATURE_BUILDER):
        original.set("daily.close", [100.0, 101.0, 102.0])
        original.set("external.vix", 15.0)
    original.freeze("external")

    snap = original.snapshot()

    # Same visible state...
    assert snap.get("external.vix") == 15.0
    assert list(snap.get_series("daily.close", 3)) == [100.0, 101.0, 102.0]
    assert snap.is_frozen("external")

    # ...but no shared mutable state. Mutating the original must not touch snap.
    with original.as_writer(NamespaceOwner.FEATURE_BUILDER):
        original.set("daily.close", [999.0])
    assert list(snap.get_series("daily.close", 3)) == [100.0, 101.0, 102.0]


def test_snapshot_resets_active_writer() -> None:
    original = InMemoryFeatureStore()
    with original.as_writer(NamespaceOwner.FEATURE_BUILDER):
        original.set("daily.close", 100.0)
        snap = original.snapshot()
        # A fresh snapshot has no active writer — enforcement starts clean.
        with pytest.raises(NamespaceOwnershipError, match="no active writer"):
            snap.set("daily.open", 99.0)


# ---------------------------------------------------------------------------
# JSON round-trip + DataFrame export
# ---------------------------------------------------------------------------


def test_export_json_round_trip() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", [100.0, 101.0, 102.0])
        store.set("external.vix", 15.0)
        store.set("external.event_calendar", "NONE")
    store.freeze("daily")

    payload = store.export_json()
    parsed = json.loads(payload)
    assert set(parsed["frozen"]) == {"daily"}

    restored = InMemoryFeatureStore.from_json(payload)
    assert restored.get("external.vix") == 15.0
    assert restored.get("external.event_calendar") == "NONE"
    assert list(restored.get_series("daily.close", 3)) == [100.0, 101.0, 102.0]
    assert restored.is_frozen("daily")


def test_export_dataframe_aligns_series_in_namespace() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", [100.0, 101.0, 102.0])
        store.set("daily.high", [100.5, 101.5, 102.5])
        store.set("daily.regime_flag", "BULL")  # scalar - excluded from frame
    df = store.export_dataframe("daily")
    assert set(df.columns) == {"close", "high"}
    assert len(df) == 3
    assert df["close"].iloc[-1] == 102.0


def test_export_dataframe_empty_when_no_series() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("external.vix", 15.0)
    df = store.export_dataframe("external")
    assert df.empty


def test_export_dataframe_unknown_namespace_rejected() -> None:
    store = InMemoryFeatureStore()
    with pytest.raises(UnknownNamespaceError):
        store.export_dataframe("mystery")


# ---------------------------------------------------------------------------
# NaN handling
# ---------------------------------------------------------------------------


def test_get_returns_none_when_last_value_nan() -> None:
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", pd.Series([100.0, 101.0, float("nan")]))
    assert store.get("daily.close") is None
