"""Reference in-memory ``MarketFeatureStore`` (§5).

Design decisions:

- One flat dotted key space; the first segment identifies the owner.
- Each key holds either a scalar (``int``/``float``/``bool``/``str``/``None``)
  or a ``pandas.Series``.
- ``get(key)`` returns the scalar; for series keys it returns the *last* value
  so callers with only ``get`` still see current state. ``get_series`` returns
  the tail of ``n`` values.
- Writes are gated by an *active writer* set via ``as_writer(owner)``. This is
  the enforcement mechanism the spec asks for in §5.3 without changing
  ``set()``'s signature — the store simply refuses writes whose namespace
  owner does not match the active writer, and refuses any write to a frozen
  namespace.
- ``snapshot()`` returns a fully independent deep copy, including series data.
- ``export_json()`` is lossless for scalar-only namespaces and includes series
  as ``{"__series__": [...]}`` markers for round-trip. ``export_dataframe``
  aligns series-valued keys within a namespace on an outer-join index.

Thread-safety: not designed for concurrent writers. The MIE pipeline runs one
layer at a time inside a single ``evaluate()`` call, so a single active writer
suffices.
"""

from __future__ import annotations

import copy
import json
import math
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

import pandas as pd

from ..errors import (
    NamespaceFrozenError,
    NamespaceOwnershipError,
    UnknownNamespaceError,
)
from .namespaces import NAMESPACE_OWNERS, NamespaceOwner, namespace_of


class InMemoryFeatureStore:
    """In-process ``MarketFeatureStore`` implementation.

    Instances are cheap; the intended use is one store per ``evaluate()`` call
    (or per replay tick). Callers hydrate raw namespaces, freeze them, and
    hand the store to MIE.
    """

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._frozen: set[str] = set()
        self._active_writer: NamespaceOwner | None = None

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def get(self, key: str) -> float | bool | str | None:
        value = self._data.get(key)
        if isinstance(value, pd.Series):
            if len(value) == 0:
                return None
            last = value.iloc[-1]
            # Return native scalars; NaN → None so callers can branch cleanly.
            if isinstance(last, float) and math.isnan(last):
                return None
            return _coerce_scalar(last)
        return _coerce_scalar(value)

    def get_series(self, key: str, n: int) -> pd.Series:
        if n <= 0:
            raise ValueError(f"get_series n must be positive, got {n}")
        value = self._data.get(key)
        if value is None:
            return pd.Series(dtype="float64")
        if not isinstance(value, pd.Series):
            raise TypeError(f"key {key!r} holds a scalar, not a series")
        if len(value) <= n:
            return value.copy()
        return value.iloc[-n:].copy()

    def exists(self, key: str) -> bool:
        return key in self._data

    def group(self, namespace: str) -> Mapping[str, Any]:
        _require_known_namespace(namespace)
        prefix = f"{namespace}."
        out: dict[str, Any] = {}
        for k, v in self._data.items():
            if k.startswith(prefix):
                out[k[len(prefix):]] = v
        return out

    def keys(self) -> list[str]:
        return sorted(self._data.keys())

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def set(self, key: str, value: Any) -> None:
        ns = namespace_of(key)
        self._check_write_allowed(ns)
        self._data[key] = _normalize_value(value)

    def set_many(self, values: Mapping[str, Any]) -> None:
        # Validate the whole batch before mutating so partial writes never
        # land on an ownership / freeze failure.
        for key in values:
            self._check_write_allowed(namespace_of(key))
        for key, value in values.items():
            self._data[key] = _normalize_value(value)

    @contextmanager
    def as_writer(self, owner: NamespaceOwner) -> Iterator[None]:
        """Activate ``owner`` as the sole permitted writer inside the block.

        Nesting is allowed as long as the same owner is used both times;
        conflicting nested writers raise ``NamespaceOwnershipError`` so silent
        bugs surface immediately.
        """
        if self._active_writer is not None and self._active_writer is not owner:
            raise NamespaceOwnershipError(
                f"cannot activate writer {owner.value} — writer "
                f"{self._active_writer.value} is already active"
            )
        previous = self._active_writer
        self._active_writer = owner
        try:
            yield
        finally:
            self._active_writer = previous

    def _check_write_allowed(self, namespace: str) -> None:
        owner = _owner_of(namespace)
        if namespace in self._frozen:
            raise NamespaceFrozenError(
                f"namespace {namespace!r} is frozen; writes are not permitted"
            )
        if self._active_writer is None:
            raise NamespaceOwnershipError(
                f"no active writer; wrap writes in `with store.as_writer({owner.value}): ...`"
            )
        if self._active_writer is not owner:
            raise NamespaceOwnershipError(
                f"writer {self._active_writer.value} cannot write to namespace "
                f"{namespace!r} owned by {owner.value}"
            )

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def freeze(self, namespace: str) -> None:
        _require_known_namespace(namespace)
        self._frozen.add(namespace)

    def is_frozen(self, namespace: str) -> bool:
        return namespace in self._frozen

    # ------------------------------------------------------------------
    # Interop / replay
    # ------------------------------------------------------------------

    def export_json(self) -> str:
        payload = {
            "frozen": sorted(self._frozen),
            "data": {k: _to_jsonable(v) for k, v in self._data.items()},
        }
        return json.dumps(payload, sort_keys=True, default=_json_default)

    @classmethod
    def from_json(cls, payload: str) -> InMemoryFeatureStore:
        """Rehydrate a store produced by ``export_json``. Preserves freeze state."""
        parsed = json.loads(payload)
        store = cls()
        for k, v in parsed.get("data", {}).items():
            store._data[k] = _from_jsonable(v)
        for ns in parsed.get("frozen", []):
            store._frozen.add(ns)
        return store

    def export_dataframe(self, namespace: str) -> pd.DataFrame:
        _require_known_namespace(namespace)
        prefix = f"{namespace}."
        series_by_col: dict[str, pd.Series] = {}
        for k, v in self._data.items():
            if not k.startswith(prefix):
                continue
            if isinstance(v, pd.Series):
                series_by_col[k[len(prefix):]] = v
        if not series_by_col:
            return pd.DataFrame()
        return pd.DataFrame(series_by_col).sort_index()

    def snapshot(self) -> InMemoryFeatureStore:
        """Return a fully independent deep copy. Active-writer state is reset."""
        clone = InMemoryFeatureStore()
        for k, v in self._data.items():
            clone._data[k] = v.copy() if isinstance(v, pd.Series) else copy.deepcopy(v)
        clone._frozen = set(self._frozen)
        # A fresh snapshot has no active writer — enforcement starts clean.
        clone._active_writer = None
        return clone


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _owner_of(namespace: str) -> NamespaceOwner:
    try:
        return NAMESPACE_OWNERS[namespace]
    except KeyError as e:
        raise UnknownNamespaceError(
            f"unknown namespace {namespace!r}; register it in NAMESPACE_OWNERS"
        ) from e


def _require_known_namespace(namespace: str) -> None:
    if namespace not in NAMESPACE_OWNERS:
        raise UnknownNamespaceError(
            f"unknown namespace {namespace!r}; register it in NAMESPACE_OWNERS"
        )


def _normalize_value(value: Any) -> Any:
    """Convert list-like inputs to ``pd.Series`` so downstream reads are uniform."""
    if isinstance(value, pd.Series):
        return value.copy()
    if isinstance(value, (list, tuple)):
        return pd.Series(list(value))
    return value


def _coerce_scalar(value: Any) -> float | bool | str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        f = float(value)
        if math.isnan(f):
            return None
        return f
    if isinstance(value, str):
        return value
    # numpy scalar types — fall through via Python conversion.
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return str(value)


_SERIES_TAG = "__series__"
_INDEX_TAG = "__index__"


def _to_jsonable(value: Any) -> Any:
    if isinstance(value, pd.Series):
        return {
            _SERIES_TAG: [_json_safe(x) for x in value.tolist()],
            _INDEX_TAG: [_json_safe(x) for x in value.index.tolist()],
        }
    return _json_safe(value)


def _json_safe(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        if math.isnan(value):
            return None
        return value
    # numpy scalars
    try:
        return _json_safe(value.item())  # type: ignore[attr-defined]
    except AttributeError:
        return str(value)


def _from_jsonable(value: Any) -> Any:
    if isinstance(value, dict) and _SERIES_TAG in value:
        data = value[_SERIES_TAG]
        idx = value.get(_INDEX_TAG)
        return pd.Series(data, index=idx)
    return value


def _json_default(value: Any) -> Any:  # pragma: no cover - only hit for exotic types
    try:
        return value.item()
    except AttributeError:
        return str(value)


__all__ = ["InMemoryFeatureStore"]
