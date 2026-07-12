"""M6 acceptance: end-to-end evaluate() on a fixture store produces a complete
valid MarketSnapshot; the disallowed path has zeroed governance fields; the
publishing helper writes exactly the documented market.* keys."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from mie import (
    InMemoryFeatureStore,
    MarketIntelligenceEngine,
    NamespaceOwner,
    snapshot_to_features,
)
from mie.contracts import (
    Direction,
    MarketInputs,
    MarketRegime,
    MarketSnapshot,
    PositionSize,
)
from mie.errors import MIEInputError
from mie.feature_store import RAW_NAMESPACES
from tests.fixtures.builder import build_store_from_yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "fixtures"
CONFIG = REPO_ROOT / "config"

IST = ZoneInfo("Asia/Kolkata")


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def engine() -> MarketIntelligenceEngine:
    return MarketIntelligenceEngine.default(
        config_path=CONFIG / "mie_default.yaml",
        asset_profile_path=CONFIG / "assets" / "nifty.yaml",
    )


@pytest.fixture
def trend_up_store() -> InMemoryFeatureStore:
    """Frozen store hydrated from the trend_up_day fixture (see YAML)."""
    return build_store_from_yaml(FIXTURES / "trend_up_day.yaml")


def _inputs(store, profile, *, prev: MarketSnapshot | None = None) -> MarketInputs:
    return MarketInputs(
        snapshot_id="snap-1",
        sequence=0,
        session_id="sess-1",
        # Wednesday 2026-01-07 11:15 IST — TREND_HOURS, non-expiry.
        timestamp=datetime(2026, 1, 7, 11, 15, tzinfo=IST),
        asset=profile,
        store=store,
        previous_snapshot=prev,
    )


# ---------------------------------------------------------------------------
# Positive path — tradeable snapshot
# ---------------------------------------------------------------------------


def test_end_to_end_tradeable_snapshot(engine, trend_up_store, nifty_profile) -> None:
    snap = engine.evaluate(_inputs(trend_up_store, nifty_profile))

    # Complete MarketSnapshot round-trips through JSON.
    restored = MarketSnapshot.model_validate_json(snap.model_dump_json())
    assert restored == snap

    # The trend_up fixture is a strong bullish scene — regime should be non-null,
    # and at minimum we shouldn't have degraded to UNKNOWN.
    assert snap.market_regime is not MarketRegime.UNKNOWN
    assert snap.session_phase.value == "TREND_HOURS"
    # Reasons accumulate from every layer.
    assert len(snap.reasons) >= 3


def test_session_layer_wrote_session_namespace(engine, trend_up_store, nifty_profile) -> None:
    engine.evaluate(_inputs(trend_up_store, nifty_profile))
    for key in ("session.phase", "session.minutes_since_open", "session.is_expiry_day"):
        assert trend_up_store.exists(key), key


def test_evaluate_does_not_write_market_namespace(
    engine, trend_up_store, nifty_profile
) -> None:
    engine.evaluate(_inputs(trend_up_store, nifty_profile))
    market_keys = [k for k in trend_up_store.keys() if k.startswith("market.")]  # noqa: SIM118
    assert market_keys == [], market_keys


# ---------------------------------------------------------------------------
# Disallowed path — zeroed governance fields
# ---------------------------------------------------------------------------


def test_disallowed_snapshot_zeroed(engine, trend_up_store, nifty_profile) -> None:
    # PRE_OPEN forces MarketRegime.NO_TRADE → trade_allowed=False.
    inputs = MarketInputs(
        snapshot_id="snap-2",
        sequence=0,
        session_id="sess-2",
        timestamp=datetime(2026, 1, 7, 9, 5, tzinfo=IST),
        asset=nifty_profile,
        store=trend_up_store,
        previous_snapshot=None,
    )
    snap = engine.evaluate(inputs)

    assert snap.trade_allowed is False
    assert snap.recommended_strategies == []
    assert snap.recommended_direction is Direction.NONE
    # Governance fields zeroed and consistent.
    assert snap.risk.position_size is PositionSize.ZERO
    assert snap.risk.position_size_fraction == 0.0
    assert snap.risk.risk_percent == 0.0
    assert snap.risk.max_trades_today == 0
    assert snap.risk.allow_reentry is False
    assert snap.risk.allow_pyramiding is False


def test_degraded_snapshot_on_short_series(engine, nifty_profile) -> None:
    # A minimal store — passes freeze precondition but not the short-series check.
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", [100.0, 101.0, 102.0])
        store.set("hourly.close", [100.0])
        store.set("tf15.close", [100.0])
        store.set("tf5.close", [100.0])
    for ns in RAW_NAMESPACES:
        store.freeze(ns)

    snap = engine.evaluate(_inputs(store, nifty_profile))
    assert snap.market_regime is MarketRegime.UNKNOWN
    assert snap.trade_allowed is False
    assert snap.confidence == 0
    assert snap.market_quality == 0
    assert snap.recommended_strategies == []
    assert snap.recommended_direction is Direction.NONE


def test_unfrozen_raw_namespace_raises(engine, nifty_profile) -> None:
    store = InMemoryFeatureStore()  # nothing frozen
    with pytest.raises(MIEInputError, match="frozen"):
        engine.evaluate(_inputs(store, nifty_profile))


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------


def test_evaluate_is_deterministic(engine, trend_up_store, nifty_profile) -> None:
    inputs = _inputs(trend_up_store, nifty_profile)
    a = engine.evaluate(inputs).model_dump_json()
    # Second run gets a fresh, but structurally identical, store snapshot to
    # avoid any hidden mutable-state coupling.
    inputs2 = _inputs(trend_up_store.snapshot(), nifty_profile)
    b = engine.evaluate(inputs2).model_dump_json()
    assert a == b


# ---------------------------------------------------------------------------
# Publishing helper
# ---------------------------------------------------------------------------


EXPECTED_MARKET_KEYS = {
    "market.bias",
    "market.session_phase",
    "market.regime",
    "market.previous_regime",
    "market.regime_transition",
    "market.trend_strength",
    "market.volatility",
    "market.structure",
    "market.confidence",
    "market.quality",
    "market.trade_allowed",
    "market.direction",
}


def test_snapshot_to_features_publishes_exact_key_set(
    engine, trend_up_store, nifty_profile
) -> None:
    snap = engine.evaluate(_inputs(trend_up_store, nifty_profile))
    features = snapshot_to_features(snap)
    assert set(features.keys()) == EXPECTED_MARKET_KEYS


def test_publishing_writes_only_market_namespace(
    engine, trend_up_store, nifty_profile
) -> None:
    snap = engine.evaluate(_inputs(trend_up_store, nifty_profile))

    features = snapshot_to_features(snap)
    # snapshot() gives us a fresh writable store — the raw namespaces stay
    # frozen so a stray write to the wrong namespace would raise loudly.
    fresh = trend_up_store.snapshot()
    with fresh.as_writer(NamespaceOwner.MIE_PUBLISH):
        fresh.set_many(features)

    # market.* keys added; no other new namespaces touched.
    added = set(fresh.keys()) - set(trend_up_store.keys())
    assert added == EXPECTED_MARKET_KEYS, added


def test_publishing_helper_output_is_json_safe(engine, trend_up_store, nifty_profile) -> None:
    snap = engine.evaluate(_inputs(trend_up_store, nifty_profile))
    payload = snapshot_to_features(snap)
    # Round-trip through JSON — the helper's output must be JSON-safe.
    round_trip = json.loads(json.dumps(payload))
    assert set(round_trip.keys()) == EXPECTED_MARKET_KEYS
