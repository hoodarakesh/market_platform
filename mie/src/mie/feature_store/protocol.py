"""MarketFeatureStore Protocol (§5.1).

Structural typing only — any implementation matching this shape is a valid
store. The reference in-memory implementation lands in M1.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import AbstractContextManager
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    import pandas as pd

    from .namespaces import NamespaceOwner


@runtime_checkable
class MarketFeatureStore(Protocol):
    """Canonical representation of the market. Sole input to MIE analyzers.

    Namespace-guarded writes: ``set()`` on a frozen namespace or an unowned
    namespace raises (see ``mie.errors``). ``get()`` on an absent key returns
    ``None``; use ``exists()`` for optional features.
    """

    # --- Read ---
    def get(self, key: str) -> float | bool | str | None: ...

    def get_series(self, key: str, n: int) -> pd.Series: ...

    def exists(self, key: str) -> bool: ...

    def group(self, namespace: str) -> Mapping[str, Any]: ...

    def keys(self) -> list[str]: ...

    # --- Write (namespace-guarded, see §5.3) ---
    def set(self, key: str, value: Any) -> None: ...

    def set_many(self, values: Mapping[str, Any]) -> None: ...

    def as_writer(self, owner: NamespaceOwner) -> AbstractContextManager[None]: ...

    # --- Lifecycle ---
    def freeze(self, namespace: str) -> None: ...

    def is_frozen(self, namespace: str) -> bool: ...

    # --- Interop / replay ---
    def export_json(self) -> str: ...

    def export_dataframe(self, namespace: str) -> pd.DataFrame: ...

    def snapshot(self) -> MarketFeatureStore: ...
