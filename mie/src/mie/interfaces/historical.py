"""HistoricalContextProvider Protocol — v1 defines the seam only.

Concrete implementation is deferred. Intended to eventually read
``learning.*`` to adapt scoring based on historical outcomes.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class HistoricalContextProvider(Protocol):
    """Provides historical context/statistics to adaptive scorers."""

    def lookup(self, key: str, default: Any = None) -> Any: ...
