"""M2: Session analyzer resolves phases from config, flags expiry, and writes session.* only."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

from mie.analyzers import AnalyzerContext, RuleSessionAnalyzer
from mie.config import load_config
from mie.contracts import SessionPhase
from mie.errors import NamespaceOwnershipError
from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


@pytest.fixture
def store() -> InMemoryFeatureStore:
    store = InMemoryFeatureStore()
    for ns in RAW_NAMESPACES:
        store.freeze(ns)
    return store


@pytest.mark.parametrize(
    "hour_min, expected_phase",
    [
        ((9, 5), SessionPhase.PRE_OPEN),
        ((9, 20), SessionPhase.OPENING),
        ((10, 0), SessionPhase.DISCOVERY),
        ((11, 30), SessionPhase.TREND_HOURS),
        ((13, 30), SessionPhase.MIDDAY),
        ((14, 30), SessionPhase.POWER_HOUR),
        ((15, 15), SessionPhase.CLOSING),
        ((16, 0), SessionPhase.POST_CLOSE),
    ],
)
def test_phase_resolved_from_time(cfg, store, nifty_profile, hour_min, expected_phase) -> None:
    # A Wednesday — non-expiry so we exercise the pure phase resolution path.
    ts = datetime(2026, 1, 7, hour_min[0], hour_min[1], tzinfo=IST)
    result = RuleSessionAnalyzer().analyze(
        store, cfg, AnalyzerContext(timestamp=ts, asset=nifty_profile)
    )
    assert result.value is expected_phase


def test_expiry_day_overrides_active_phase(cfg, store, nifty_profile) -> None:
    # 2026-01-08 is a Thursday — matches default expiry_weekday.
    ts = datetime(2026, 1, 8, 11, 30, tzinfo=IST)
    result = RuleSessionAnalyzer().analyze(
        store, cfg, AnalyzerContext(timestamp=ts, asset=nifty_profile)
    )
    assert result.value is SessionPhase.EXPIRY
    assert store.get("session.is_expiry_day") is True


def test_expiry_flag_does_not_override_pre_open(cfg, store, nifty_profile) -> None:
    ts = datetime(2026, 1, 8, 9, 5, tzinfo=IST)  # Thursday pre-open
    result = RuleSessionAnalyzer().analyze(
        store, cfg, AnalyzerContext(timestamp=ts, asset=nifty_profile)
    )
    assert result.value is SessionPhase.PRE_OPEN
    assert store.get("session.is_expiry_day") is True


def test_session_writes_only_session_namespace(cfg, store, nifty_profile) -> None:
    ts = datetime(2026, 1, 7, 11, 0, tzinfo=IST)
    RuleSessionAnalyzer().analyze(
        store, cfg, AnalyzerContext(timestamp=ts, asset=nifty_profile)
    )
    written = [k for k in store.keys() if k.startswith("session.")]  # noqa: SIM118 - store method, not dict
    assert set(written) == {"session.phase", "session.minutes_since_open", "session.is_expiry_day"}
    non_session = [k for k in store.keys() if not k.startswith("session.")]  # noqa: SIM118 - store method, not dict
    assert non_session == []


def test_session_cannot_write_to_other_namespaces(cfg, store, nifty_profile) -> None:
    """Sanity check: even though the analyzer runs, other namespaces stay off-limits.

    Verified by trying to write market.* from within the same MIE_SESSION context.
    """
    with store.as_writer(NamespaceOwner.MIE_SESSION), pytest.raises(NamespaceOwnershipError):
        store.set("market.bias", "BULLISH")


def test_minutes_since_open(cfg, store, nifty_profile) -> None:
    # Session opens 09:15; at 11:00 we should be 105 minutes in.
    ts = datetime(2026, 1, 7, 11, 0, tzinfo=IST)
    RuleSessionAnalyzer().analyze(
        store, cfg, AnalyzerContext(timestamp=ts, asset=nifty_profile)
    )
    assert store.get("session.minutes_since_open") == 105


def test_missing_context_degrades_post_close(cfg, store) -> None:
    result = RuleSessionAnalyzer().analyze(store, cfg, AnalyzerContext())
    assert result.value is SessionPhase.POST_CLOSE
    assert result.warnings
    assert store.get("session.phase") == "POST_CLOSE"


def test_phase_boundaries_come_from_config_only(
    cfg, store, nifty_profile, default_config_path: Path, tmp_path: Path
) -> None:
    """Shifting OPENING's window in YAML must move which times resolve to it —
    no code change involved. This is the spec's 'phase boundaries from config only'
    acceptance line."""
    raw = yaml.safe_load(default_config_path.read_text())
    raw["session"]["phases"]["OPENING"] = {"start": "10:00", "end": "10:30"}
    raw["session"]["phases"]["DISCOVERY"] = {"start": "10:30", "end": "11:30"}
    shifted_path = tmp_path / "shifted.yaml"
    shifted_path.write_text(yaml.safe_dump(raw))
    shifted_cfg = load_config(shifted_path)

    ts_default_opening = datetime(2026, 1, 7, 9, 20, tzinfo=IST)
    ts_new_opening = datetime(2026, 1, 7, 10, 15, tzinfo=IST)

    # Under the default config, 09:20 → OPENING and 10:15 → DISCOVERY.
    assert (
        RuleSessionAnalyzer()
        .analyze(store, cfg, AnalyzerContext(timestamp=ts_default_opening, asset=nifty_profile))
        .value
        is SessionPhase.OPENING
    )

    # Under the shifted config, the same times swap phases.
    fresh_store = InMemoryFeatureStore()
    for ns in RAW_NAMESPACES:
        fresh_store.freeze(ns)
    assert (
        RuleSessionAnalyzer()
        .analyze(
            fresh_store,
            shifted_cfg,
            AnalyzerContext(timestamp=ts_default_opening, asset=nifty_profile),
        )
        .value
        is SessionPhase.POST_CLOSE  # 09:20 no longer fits any window in the shifted config
    )
    assert (
        RuleSessionAnalyzer()
        .analyze(
            fresh_store,
            shifted_cfg,
            AnalyzerContext(timestamp=ts_new_opening, asset=nifty_profile),
        )
        .value
        is SessionPhase.OPENING
    )
