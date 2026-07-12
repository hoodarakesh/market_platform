"""M3 acceptance: FeatureDependencyGraph has no cycles and every `market.*`
key traces back to at least one raw namespace key.

Uses a hand-built ``EvaluationTrace`` (matching the fixed MIE pipeline
order) plus a hand-built provenance dict, so the graph-construction logic
is tested in isolation from a live MIE run. ``test_dependency_graph_live.py``
cross-checks the same invariants against a real ``evaluate_traced()`` call.
"""

from __future__ import annotations

from mie.trace import EvaluationTrace, LayerTrace

from mre.trace import FeatureDependencyGraph, build_dependency_graph

_PIPELINE_LAYERS = (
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
)

# features_read per layer, mirroring MIE's actual declarations for a
# representative (non-degraded, trend-branch) evaluation.
_FEATURES_READ_BY_LAYER: dict[str, list[str]] = {
    "context": ["daily.close"],
    "session": [],
    "trend": ["hourly.adx", "hourly.adx_slope"],
    "volatility": ["hourly.atr", "hourly.close"],
    "structure": ["tf15.close"],
    "regime": ["hourly.rsi"],
    "transition": [],
    "confidence": [],
    "quality": ["external.breadth"],
    "strategy": ["hourly.ema9", "hourly.ema20", "hourly.ema50"],
    "risk": [],
}

_PROVENANCE = {
    "daily.close": {"key": "daily.close", "inputs": [], "function": "repository.raw_candle", "version": "1.0"},
    "hourly.close": {"key": "hourly.close", "inputs": [], "function": "repository.raw_candle", "version": "1.0"},
    "hourly.adx": {"key": "hourly.adx", "inputs": ["hourly.high", "hourly.low", "hourly.close"], "function": "adx(period=14)", "version": "1.0"},
    "hourly.adx_slope": {"key": "hourly.adx_slope", "inputs": ["hourly.adx"], "function": "adx_slope", "version": "1.0"},
    "hourly.atr": {"key": "hourly.atr", "inputs": ["hourly.high", "hourly.low", "hourly.close"], "function": "atr(period=14)", "version": "1.0"},
    "hourly.rsi": {"key": "hourly.rsi", "inputs": ["hourly.close"], "function": "rsi(period=14)", "version": "1.0"},
    "hourly.ema9": {"key": "hourly.ema9", "inputs": ["hourly.close"], "function": "ema(period=9)", "version": "1.0"},
    "hourly.ema20": {"key": "hourly.ema20", "inputs": ["hourly.close"], "function": "ema(period=20)", "version": "1.0"},
    "hourly.ema50": {"key": "hourly.ema50", "inputs": ["hourly.close"], "function": "ema(period=50)", "version": "1.0"},
    "tf15.close": {"key": "tf15.close", "inputs": [], "function": "repository.raw_candle", "version": "1.0"},
    "external.breadth": {"key": "external.breadth", "inputs": [], "function": "repository.external_close", "version": "1.0"},
}


def _sample_trace() -> EvaluationTrace:
    return EvaluationTrace(
        layers=[
            LayerTrace(layer=name, features_read=_FEATURES_READ_BY_LAYER[name])
            for name in _PIPELINE_LAYERS
        ],
        total_elapsed_us=1000,
    )


def _has_cycle(graph: FeatureDependencyGraph) -> bool:
    white, gray, black = 0, 1, 2
    color = {key: white for key in graph.nodes}

    def visit(key: str) -> bool:
        color[key] = gray
        for upstream_key in graph.nodes[key].inputs:
            if upstream_key not in graph.nodes:
                continue  # dangling reference to an undeclared key — not a cycle
            if color[upstream_key] == gray:
                return True  # back edge -> cycle
            if color[upstream_key] == white and visit(upstream_key):
                return True
        color[key] = black
        return False

    return any(color[k] == white and visit(k) for k in graph.nodes)


def test_graph_has_no_cycles() -> None:
    graph = build_dependency_graph(_PROVENANCE, _sample_trace())
    assert not _has_cycle(graph)


def test_every_market_key_reachable_from_raw_namespace() -> None:
    graph = build_dependency_graph(_PROVENANCE, _sample_trace())
    raw_keys = {k for k, n in graph.nodes.items() if n.kind == "raw_ohlc"}
    assert raw_keys, "fixture provenance must include at least one raw key"

    market_keys = [k for k in graph.nodes if k.startswith("market.")]
    assert len(market_keys) == 12  # exact §10 snapshot_to_features key count

    for market_key in market_keys:
        upstream = set(graph.upstream(market_key))
        assert upstream & raw_keys, f"{market_key} never reaches a raw key: {upstream}"


def test_indicator_nodes_classified_correctly() -> None:
    graph = build_dependency_graph(_PROVENANCE, _sample_trace())
    assert graph.nodes["daily.close"].kind == "raw_ohlc"
    assert graph.nodes["hourly.adx"].kind == "indicator"
    assert graph.nodes["hourly.adx_slope"].kind == "indicator"
    assert graph.nodes["hourly.adx_slope"].inputs == ["hourly.adx"]


def test_analyzer_nodes_chain_in_pipeline_order() -> None:
    graph = build_dependency_graph(_PROVENANCE, _sample_trace())
    # regime depends on the trend node (chain) plus its declared raw read.
    assert "mie.structure" in graph.nodes["mie.regime"].inputs
    assert "hourly.rsi" in graph.nodes["mie.regime"].inputs
    # risk is the last analyzer layer; nothing downstream of it in the chain.
    assert graph.downstream("mie.risk") == [] or all(
        not k.startswith("mie.") for k in graph.downstream("mie.risk")
    )


def test_direction_node_depends_on_context() -> None:
    graph = build_dependency_graph(_PROVENANCE, _sample_trace())
    assert graph.nodes["mie.direction"].inputs == ["mie.context"]
    assert "market.direction" in graph.downstream("mie.direction")


def test_market_trade_allowed_depends_on_regime_confidence_quality() -> None:
    graph = build_dependency_graph(_PROVENANCE, _sample_trace())
    inputs = set(graph.nodes["market.trade_allowed"].inputs)
    assert inputs == {"mie.regime", "mie.confidence", "mie.quality"}


def test_to_dot_produces_valid_looking_output() -> None:
    graph = build_dependency_graph(_PROVENANCE, _sample_trace())
    dot = graph.to_dot()
    assert dot.startswith("digraph")
    assert '"market.confidence"' in dot
    assert "->" in dot


def test_upstream_and_downstream_are_inverses_on_a_direct_edge() -> None:
    graph = build_dependency_graph(_PROVENANCE, _sample_trace())
    assert "hourly.adx" in graph.upstream("hourly.adx_slope", depth=1)
    assert "hourly.adx_slope" in graph.downstream("hourly.adx", depth=1)


def test_upstream_unknown_key_returns_empty() -> None:
    graph = build_dependency_graph(_PROVENANCE, _sample_trace())
    assert graph.upstream("nonexistent.key") == []
