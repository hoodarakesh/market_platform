"""OptionChainAnalyzer Protocol — v1 defines the seam only.

Concrete implementation is M8-deferred. Kept here so DI wiring for v1 can
accept an optional slot without conditional imports.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from ..analyzers.base import LayerResult

if TYPE_CHECKING:
    from ..analyzers.base import AnalyzerContext
    from ..config import MIEConfig
    from ..feature_store.protocol import MarketFeatureStore


@runtime_checkable
class OptionChainAnalyzer(Protocol):
    """Reads ``option_chain.*`` from the store and returns positioning features.

    Not called in v1; the engine simply passes ``None`` and skips this layer.
    """

    def analyze(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult: ...


__all__ = ["OptionChainAnalyzer"]
