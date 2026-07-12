"""Single import point for the Market Feature Store.

Written so ``feature_store/`` can be extracted into a shared
``market_feature_store`` package later without touching MIE call sites — only
this ``__init__`` needs to change.
"""

from .in_memory import InMemoryFeatureStore
from .namespaces import (
    DERIVED_NAMESPACES,
    NAMESPACE_OWNERS,
    RAW_NAMESPACES,
    NamespaceOwner,
)
from .protocol import MarketFeatureStore

__all__ = [
    "MarketFeatureStore",
    "InMemoryFeatureStore",
    "RAW_NAMESPACES",
    "DERIVED_NAMESPACES",
    "NAMESPACE_OWNERS",
    "NamespaceOwner",
]
