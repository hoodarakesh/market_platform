"""M1 acceptance: the fixture builder produces a fully-populated frozen store."""

from __future__ import annotations

from pathlib import Path

import pytest

from mie.feature_store import RAW_NAMESPACES
from tests.fixtures.builder import build_store_from_dict, build_store_from_yaml

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def test_trend_up_fixture_freezes_every_raw_namespace() -> None:
    store = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    for ns in RAW_NAMESPACES:
        assert store.is_frozen(ns), ns


def test_trend_up_fixture_hydrates_expected_keys() -> None:
    store = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    # Scalars round-tripped as scalars.
    assert store.get("external.vix") == 13.8
    assert store.get("external.event_calendar") == "NONE"
    assert store.get("option_chain.max_pain") == 200.0
    # Series accessible with expected tails.
    daily = store.get_series("daily.close", 220)
    assert len(daily) == 220
    assert daily.iloc[-1] == 209.5
    hourly = store.get_series("hourly.close", 70)
    assert len(hourly) == 70


def test_builder_rejects_non_raw_namespace(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("session:\n  phase: OPENING\n")
    with pytest.raises(ValueError, match="non-raw"):
        build_store_from_yaml(bad)


def test_builder_rejects_non_mapping_root(tmp_path: Path) -> None:
    bad = tmp_path / "list.yaml"
    bad.write_text("- 1\n- 2\n")
    with pytest.raises(ValueError, match="mapping"):
        build_store_from_yaml(bad)


def test_builder_rejects_non_mapping_namespace(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("daily: [1, 2, 3]\n")
    with pytest.raises(ValueError, match="mapping"):
        build_store_from_yaml(bad)


def test_from_dict_matches_from_yaml_shape() -> None:
    store = build_store_from_dict(
        {
            "daily": {"close": list(range(220))},
            "hourly": {"close": list(range(70))},
            "tf15": {"close": list(range(45))},
            "tf5": {"close": list(range(45))},
            "external": {"vix": 15.0},
            "option_chain": {"max_pain": 24000.0},
        }
    )
    for ns in RAW_NAMESPACES:
        assert store.is_frozen(ns)
    assert store.get("external.vix") == 15.0


def test_from_dict_rejects_non_raw_namespace() -> None:
    with pytest.raises(ValueError, match="non-raw"):
        build_store_from_dict({"session": {"phase": "OPENING"}})
