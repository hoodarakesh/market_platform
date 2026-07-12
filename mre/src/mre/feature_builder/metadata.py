"""Per-feature provenance for the ``FeatureDependencyGraph`` (§6, §12.4).

For every derived feature key the builder writes (e.g. ``hourly.ema20``),
provenance records the raw inputs it depended on, the computing function's
name, and a version tag. Callers write the resulting registry into the
store's ``_meta.*`` namespace (see ``builder.py``); MIE analyzers never read
``_meta.*`` — only trace and graph tooling do.

Stdlib only (``dataclasses``) — this module obeys the same import
restriction as the rest of ``feature_builder/`` (stdlib, numpy, pandas,
``mie.feature_store``; no pydantic, no other MRE subpackage).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class FeatureProvenance:
    """One row: how ``key`` was computed."""

    key: str
    inputs: list[str] = field(default_factory=list)
    function: str = ""
    version: str = "1.0"

    def __post_init__(self) -> None:
        if not self.key:
            raise ValueError("FeatureProvenance.key must be non-empty")
        if not self.function:
            raise ValueError("FeatureProvenance.function must be non-empty")


class ProvenanceRegistry:
    """Accumulates ``FeatureProvenance`` rows during one ``build()`` call."""

    def __init__(self) -> None:
        self._entries: dict[str, FeatureProvenance] = {}

    def record(
        self,
        key: str,
        *,
        inputs: list[str],
        function: str,
        version: str = "1.0",
    ) -> None:
        self._entries[key] = FeatureProvenance(
            key=key, inputs=list(inputs), function=function, version=version
        )

    def get(self, key: str) -> FeatureProvenance | None:
        return self._entries.get(key)

    def keys(self) -> list[str]:
        return sorted(self._entries)

    def __iter__(self):
        return iter(self._entries.values())

    def __len__(self) -> int:
        return len(self._entries)

    def as_meta_dict(self) -> dict[str, dict]:
        """Serialize into the flat ``{"_meta.<key>": {...}}`` shape the
        builder writes to the store's ``_meta`` namespace."""
        return {f"_meta.{key}": asdict(entry) for key, entry in self._entries.items()}


__all__ = ["FeatureProvenance", "ProvenanceRegistry"]
