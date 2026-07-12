"""Test-only helper to build a fully-populated frozen store from a YAML fixture.

YAML shape (see ``tests/fixtures/*.yaml``)::

    daily:
      close: [24000, 24010, 24020, ...]   # list -> pd.Series
      atr:   [80.1, 79.9, ...]
    hourly:
      close: [...]
    external:
      vix: 14.2                           # scalar
      pcr: 1.15
    option_chain:
      max_pain: 24000

Every top-level key must be a raw namespace (§5.2). The builder writes each
under the FEATURE_BUILDER role and then freezes every raw namespace so the
store looks exactly like one handed to MIE by the upstream Feature Builder.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)


def build_store_from_yaml(path: str | Path) -> InMemoryFeatureStore:
    """Hydrate raw namespaces from ``path`` and freeze them. Test use only."""
    raw = yaml.safe_load(Path(path).read_text()) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"fixture root must be a mapping, got {type(raw).__name__}")

    unknown = set(raw.keys()) - RAW_NAMESPACES
    if unknown:
        raise ValueError(
            f"fixture contains non-raw namespaces {sorted(unknown)}; only "
            f"{sorted(RAW_NAMESPACES)} are allowed"
        )

    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        for namespace, entries in raw.items():
            if entries is None:
                continue
            if not isinstance(entries, dict):
                raise ValueError(
                    f"namespace {namespace!r} must be a mapping of key -> value"
                )
            for sub_key, value in entries.items():
                store.set(f"{namespace}.{sub_key}", value)

    for ns in RAW_NAMESPACES:
        store.freeze(ns)

    return store


def build_store_from_dict(data: dict[str, dict[str, Any]]) -> InMemoryFeatureStore:
    """In-memory equivalent of ``build_store_from_yaml`` for concise unit tests."""
    unknown = set(data.keys()) - RAW_NAMESPACES
    if unknown:
        raise ValueError(
            f"data contains non-raw namespaces {sorted(unknown)}; only "
            f"{sorted(RAW_NAMESPACES)} are allowed"
        )
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        for namespace, entries in data.items():
            for sub_key, value in entries.items():
                store.set(f"{namespace}.{sub_key}", value)
    for ns in RAW_NAMESPACES:
        store.freeze(ns)
    return store


__all__ = ["build_store_from_yaml", "build_store_from_dict"]
