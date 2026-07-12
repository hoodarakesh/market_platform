"""M1 acceptance: ``evaluate_traced()`` returns the same snapshot as
``evaluate()`` and populates a well-formed ``EvaluationTrace``."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from mie import (
    EvaluationTrace,
    LayerTrace,
    MarketIntelligenceEngine,
)
from mie.contracts import MarketInputs
from tests.fixtures.builder import build_store_from_yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "fixtures"
CONFIG = REPO_ROOT / "config"

IST = ZoneInfo("Asia/Kolkata")

EXPECTED_LAYERS = [
    "context",
    "session",
    "trend",
    "volatility",
    "structure",
    "regime",
    "transition",
    "confidence",
    "quality",
    "strategy",
    "risk",
]


@pytest.fixture(scope="module")
def engine() -> MarketIntelligenceEngine:
    return MarketIntelligenceEngine.default(
        config_path=CONFIG / "mie_default.yaml",
        asset_profile_path=CONFIG / "assets" / "nifty.yaml",
    )


def _inputs(store, profile) -> MarketInputs:
    return MarketInputs(
        snapshot_id="snap-trace",
        sequence=0,
        session_id="trace-session",
        timestamp=datetime(2026, 1, 7, 11, 15, tzinfo=IST),
        asset=profile,
        store=store,
        previous_snapshot=None,
    )


def test_evaluate_and_traced_return_identical_snapshots(engine, nifty_profile) -> None:
    """Acceptance: evaluate() and evaluate_traced().snapshot are byte-identical."""
    store = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    plain_snap = engine.evaluate(_inputs(store, nifty_profile))

    store2 = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    traced_snap, trace = engine.evaluate_traced(_inputs(store2, nifty_profile))

    assert plain_snap.model_dump_json() == traced_snap.model_dump_json()
    assert isinstance(trace, EvaluationTrace)


def test_trace_records_every_layer_in_order(engine, nifty_profile) -> None:
    store = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    _, trace = engine.evaluate_traced(_inputs(store, nifty_profile))
    layer_names = [lt.layer for lt in trace.layers]
    assert layer_names == EXPECTED_LAYERS


def test_every_layer_trace_populates_output_and_reasons(engine, nifty_profile) -> None:
    store = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    _, trace = engine.evaluate_traced(_inputs(store, nifty_profile))
    for layer in trace.layers:
        assert isinstance(layer, LayerTrace)
        assert layer.output, f"{layer.layer} has empty output"
        # elapsed_us is non-negative and total_elapsed_us covers each stage.
        assert layer.elapsed_us >= 0


def test_total_elapsed_covers_layer_sum(engine, nifty_profile) -> None:
    store = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    _, trace = engine.evaluate_traced(_inputs(store, nifty_profile))
    stages_total = sum(layer.elapsed_us for layer in trace.layers)
    # Pipeline overhead (validation, snapshot assembly) adds a little on top;
    # total must be >= sum of stages.
    assert trace.total_elapsed_us >= stages_total


def test_trace_is_content_deterministic(engine, nifty_profile) -> None:
    """Content equality across runs; timing fields legitimately vary."""
    store_a = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    store_b = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    _, trace_a = engine.evaluate_traced(_inputs(store_a, nifty_profile))
    _, trace_b = engine.evaluate_traced(_inputs(store_b, nifty_profile))
    assert trace_a.equals_ignoring_timing(trace_b)


def test_trace_round_trips_json(engine, nifty_profile) -> None:
    store = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    _, trace = engine.evaluate_traced(_inputs(store, nifty_profile))
    j = trace.model_dump_json()
    restored = EvaluationTrace.model_validate_json(j)
    assert restored.equals_ignoring_timing(trace)


def test_features_read_populated_on_price_layers(engine, nifty_profile) -> None:
    """Layers that consult the store must populate features_read; layers that
    only read ctx.values (session/transition/confidence/risk) declare []."""
    store = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    _, trace = engine.evaluate_traced(_inputs(store, nifty_profile))
    by_layer = {lt.layer: lt for lt in trace.layers}

    # Layers that consult the store on the trend_up fixture:
    assert "daily.close" in by_layer["context"].features_read
    assert set(by_layer["trend"].features_read) == {"hourly.adx", "hourly.adx_slope"}
    assert set(by_layer["volatility"].features_read) == {"hourly.atr", "hourly.close"}
    assert by_layer["structure"].features_read == ["tf15.close"]
    assert by_layer["quality"].features_read == ["external.breadth"]

    # Layers that intentionally don't read the store:
    for pure_layer in ("session", "transition", "confidence", "risk"):
        assert by_layer[pure_layer].features_read == [], pure_layer


def test_strategy_layer_features_read_from_rules(engine, nifty_profile) -> None:
    store = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    _, trace = engine.evaluate_traced(_inputs(store, nifty_profile))
    strategy_trace = next(lt for lt in trace.layers if lt.layer == "strategy")
    # Non-empty union across strategies that survived the gates. Every key
    # in the trace is dotted (namespace.subkey) or a bare feature name.
    assert strategy_trace.features_read
    assert all(isinstance(k, str) and k for k in strategy_trace.features_read)


def test_contributions_populated_on_scoring_layers(engine, nifty_profile) -> None:
    store = build_store_from_yaml(FIXTURES / "trend_up_day.yaml")
    _, trace = engine.evaluate_traced(_inputs(store, nifty_profile))
    by_layer = {lt.layer: lt for lt in trace.layers}

    # Confidence and quality contributions are the weighted per-component
    # scores; they should sum roughly to the final score.
    conf_contribs = by_layer["confidence"].contributions
    assert conf_contribs
    assert abs(sum(conf_contribs.values()) - by_layer["confidence"].output["value"]) < 1.0

    qual_contribs = by_layer["quality"].contributions
    assert qual_contribs
    assert abs(sum(qual_contribs.values()) - by_layer["quality"].output["value"]) < 1.0


def test_degraded_path_returns_empty_trace(engine, nifty_profile) -> None:
    """Short-series degradation short-circuits to an empty-layers trace."""
    from mie.feature_store import RAW_NAMESPACES, InMemoryFeatureStore, NamespaceOwner

    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", [100.0, 101.0])  # too short
    for ns in RAW_NAMESPACES:
        store.freeze(ns)

    snap, trace = engine.evaluate_traced(_inputs(store, nifty_profile))
    assert snap.trade_allowed is False
    assert trace.layers == []
    assert trace.total_elapsed_us >= 0
