"""Namespace ownership table (§5.2, §5.3).

The store enforces ownership at ``set()`` time using this table. MIE never
writes to a namespace it does not own.

``_meta`` (added for MRE M3, additive) carries per-feature provenance
(inputs, computing function, version) written by the same Feature Builder
that writes the price/indicator namespaces. It is frozen alongside the
others; MIE analyzers never read it — only replay tracing/dependency-graph
tooling does.
"""

from __future__ import annotations

from enum import Enum


class NamespaceOwner(str, Enum):
    FEATURE_BUILDER = "FEATURE_BUILDER"
    MIE_SESSION = "MIE_SESSION"
    MIE_PUBLISH = "MIE_PUBLISH"
    STRATEGY_ENGINE = "STRATEGY_ENGINE"
    LEARNING_ENGINE = "LEARNING_ENGINE"


RAW_NAMESPACES: frozenset[str] = frozenset(
    {"daily", "hourly", "tf15", "tf5", "external", "option_chain", "_meta"}
)

DERIVED_NAMESPACES: frozenset[str] = frozenset(
    {"session", "market", "strategy", "learning"}
)

NAMESPACE_OWNERS: dict[str, NamespaceOwner] = {
    "daily": NamespaceOwner.FEATURE_BUILDER,
    "hourly": NamespaceOwner.FEATURE_BUILDER,
    "tf15": NamespaceOwner.FEATURE_BUILDER,
    "tf5": NamespaceOwner.FEATURE_BUILDER,
    "external": NamespaceOwner.FEATURE_BUILDER,
    "option_chain": NamespaceOwner.FEATURE_BUILDER,
    "_meta": NamespaceOwner.FEATURE_BUILDER,
    "session": NamespaceOwner.MIE_SESSION,
    "market": NamespaceOwner.MIE_PUBLISH,
    "strategy": NamespaceOwner.STRATEGY_ENGINE,
    "learning": NamespaceOwner.LEARNING_ENGINE,
}


def namespace_of(key: str) -> str:
    """Return the leading segment of a dotted key. ``"daily.close"`` → ``"daily"``."""
    if "." not in key:
        return key
    return key.split(".", 1)[0]
