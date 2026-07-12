"""``FeatureDependencyGraph`` (§12.4).

Built once per replay from three sources:

1. **Feature Builder provenance** — the ``_meta.*`` dict a
   ``DefaultFeatureBuilder.build()`` call writes to the store. Each raw OHLC
   column becomes a ``raw_ohlc`` node with no inputs; each indicator becomes
   an ``indicator`` node whose ``inputs`` are the store keys it read.
2. **MIE layer trace** — a representative ``EvaluationTrace`` from
   ``evaluate_traced()``. Each layer becomes a ``derived_analyzer`` node
   named ``mie.<layer>``. Layers execute in a fixed order and each receives
   the accumulated ``ctx.values`` from every layer before it, so a layer's
   node depends on the layer immediately preceding it (transitively pulling
   in everything upstream) plus whatever raw store keys it declared via
   ``features_read``. This makes the analyzer segment of the graph a simple
   path — a DAG by construction, no separate cycle check needed.
3. **``snapshot_to_features`` output** — the fixed 12 ``market.*`` keys,
   each mapped to the ``mie.<layer>`` node its value originates from.

Combined with a ``DecisionTrace``, walking backwards from
``market.confidence`` through this graph reaches the raw features that
actually moved it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from mie.trace import EvaluationTrace

NodeKind = Literal["raw_ohlc", "indicator", "derived_analyzer", "derived_market"]

# Fixed MIE pipeline order — matches engine.py's _run_pipeline sequence.
_LAYER_ORDER = (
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

# market.* key -> the mie.<layer> node(s) it originates from. Keys and
# values here match snapshot_to_features's exact 12-key output (§10) and the
# fixed layer names above.
_MARKET_KEY_SOURCES: dict[str, list[str]] = {
    "market.bias": ["mie.context"],
    "market.session_phase": ["mie.session"],
    "market.regime": ["mie.regime"],
    "market.previous_regime": ["mie.regime"],
    "market.regime_transition": ["mie.transition"],
    "market.trend_strength": ["mie.trend"],
    "market.volatility": ["mie.volatility"],
    "market.structure": ["mie.structure"],
    "market.confidence": ["mie.confidence"],
    "market.quality": ["mie.quality"],
    "market.trade_allowed": ["mie.regime", "mie.confidence", "mie.quality"],
    "market.direction": ["mie.direction"],
}

_RAW_PROVENANCE_FUNCTIONS = frozenset({"repository.raw_candle", "repository.external_close"})


class FeatureNode(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str = Field(min_length=1)
    namespace: str
    kind: NodeKind
    produced_by: str
    inputs: list[str] = Field(default_factory=list)


class FeatureDependencyGraph(BaseModel):
    nodes: dict[str, FeatureNode] = Field(default_factory=dict)

    def upstream(self, key: str, depth: int | None = None) -> list[str]:
        """Every key ``key`` (transitively) depends on, nearest first."""
        return self._walk(key, depth, direction="up")

    def downstream(self, key: str, depth: int | None = None) -> list[str]:
        """Every key that (transitively) depends on ``key``, nearest first."""
        return self._walk(key, depth, direction="down")

    def to_dot(self) -> str:
        """GraphViz DOT representation for visualization."""
        lines = ["digraph feature_dependency_graph {"]
        for node in self.nodes.values():
            lines.append(f'  "{node.key}" [shape=box, label="{node.key}\\n({node.kind})"];')
        for node in self.nodes.values():
            for upstream_key in node.inputs:
                lines.append(f'  "{upstream_key}" -> "{node.key}";')
        lines.append("}")
        return "\n".join(lines)

    def _walk(self, key: str, depth: int | None, direction: str) -> list[str]:
        if key not in self.nodes and direction == "up":
            return []
        visited: set[str] = set()
        order: list[str] = []
        frontier = [key]
        current_depth = 0
        while frontier and (depth is None or current_depth < depth):
            next_frontier: list[str] = []
            for k in frontier:
                neighbors = (
                    self.nodes[k].inputs
                    if direction == "up" and k in self.nodes
                    else [n.key for n in self.nodes.values() if k in n.inputs]
                    if direction == "down"
                    else []
                )
                for n in neighbors:
                    if n not in visited:
                        visited.add(n)
                        order.append(n)
                        next_frontier.append(n)
            frontier = next_frontier
            current_depth += 1
        return order


def build_dependency_graph(
    provenance_meta: dict[str, dict],
    evaluation_trace: EvaluationTrace,
) -> FeatureDependencyGraph:
    """Assemble the graph from Feature Builder provenance + one MIE trace."""
    nodes: dict[str, FeatureNode] = {}

    # (1) Feature Builder provenance -> raw_ohlc / indicator nodes.
    for key, entry in provenance_meta.items():
        function = entry.get("function", "")
        inputs = list(entry.get("inputs", []))
        namespace = key.split(".", 1)[0] if "." in key else key
        kind: NodeKind = "raw_ohlc" if function in _RAW_PROVENANCE_FUNCTIONS else "indicator"
        nodes[key] = FeatureNode(
            key=key,
            namespace=namespace,
            kind=kind,
            produced_by=function,
            inputs=inputs,
        )

    # (2) MIE layer trace -> derived_analyzer nodes, chained in pipeline order.
    trace_by_layer = {lt.layer: lt for lt in evaluation_trace.layers}
    previous_layer_key: str | None = None
    for layer_name in _LAYER_ORDER:
        layer_trace = trace_by_layer.get(layer_name)
        node_key = f"mie.{layer_name}"
        features_read = list(layer_trace.features_read) if layer_trace else []
        inputs = list(features_read)
        if previous_layer_key is not None:
            inputs.append(previous_layer_key)
        nodes[node_key] = FeatureNode(
            key=node_key,
            namespace="mie",
            kind="derived_analyzer",
            produced_by=layer_name,
            inputs=inputs,
        )
        previous_layer_key = node_key

    # Direction is derived from context's bias output inside the engine, not
    # a traced layer of its own.
    nodes["mie.direction"] = FeatureNode(
        key="mie.direction",
        namespace="mie",
        kind="derived_analyzer",
        produced_by="engine._derive_direction",
        inputs=["mie.context"],
    )

    # (3) snapshot_to_features output -> derived_market nodes.
    for market_key, sources in _MARKET_KEY_SOURCES.items():
        nodes[market_key] = FeatureNode(
            key=market_key,
            namespace="market",
            kind="derived_market",
            produced_by="snapshot_to_features",
            inputs=list(sources),
        )

    return FeatureDependencyGraph(nodes=nodes)


__all__ = ["FeatureNode", "FeatureDependencyGraph", "build_dependency_graph"]
