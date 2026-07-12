"""M0 leftover: freeze-precondition + namespace_of helper.

Full store validation is exercised in ``test_validation.py`` against the real
``InMemoryFeatureStore``. This file keeps the small store-agnostic checks
against a hand-rolled ``_FakeStore`` so we still cover the precondition path
independently of the concrete implementation.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from mie.errors import MIEInputError
from mie.feature_store import RAW_NAMESPACES
from mie.validation import require_raw_namespaces_frozen


class _FakeStore:
    """Minimal store stand-in — only the methods validation touches."""

    def __init__(self, frozen_namespaces: set[str]) -> None:
        self._frozen = frozen_namespaces

    def get(self, key: str) -> None:
        return None

    def get_series(self, key: str, n: int):  # pragma: no cover - unused in M0
        raise NotImplementedError

    def exists(self, key: str) -> bool:
        return False

    def group(self, namespace: str) -> Mapping[str, Any]:
        return {}

    def keys(self) -> list[str]:
        return []

    def set(self, key: str, value: Any) -> None:  # pragma: no cover
        raise NotImplementedError

    def set_many(self, values: Mapping[str, Any]) -> None:  # pragma: no cover
        raise NotImplementedError

    def freeze(self, namespace: str) -> None:  # pragma: no cover
        self._frozen.add(namespace)

    def is_frozen(self, namespace: str) -> bool:
        return namespace in self._frozen

    def export_json(self) -> str:  # pragma: no cover
        return "{}"

    def export_dataframe(self, namespace: str):  # pragma: no cover
        raise NotImplementedError

    def snapshot(self):  # pragma: no cover
        return _FakeStore(set(self._frozen))


def test_frozen_raw_namespaces_pass() -> None:
    store = _FakeStore(frozen_namespaces=set(RAW_NAMESPACES))
    require_raw_namespaces_frozen(store)  # should not raise


def test_unfrozen_raw_namespace_raises_input_error() -> None:
    frozen = set(RAW_NAMESPACES) - {"hourly", "tf5"}
    store = _FakeStore(frozen_namespaces=frozen)
    with pytest.raises(MIEInputError) as exc:
        require_raw_namespaces_frozen(store)
    msg = str(exc.value)
    assert "hourly" in msg
    assert "tf5" in msg


def test_namespace_of_helper() -> None:
    from mie.feature_store.namespaces import namespace_of

    assert namespace_of("daily.close") == "daily"
    assert namespace_of("session.phase") == "session"
    assert namespace_of("bare") == "bare"
