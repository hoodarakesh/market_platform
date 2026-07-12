# MIE — Market Intelligence Engine

Pure analytical Python library that reads a **Market Feature Store** and produces an objective,
explainable `MarketSnapshot` describing the current market environment.

MIE does **not** generate BUY/SELL signals, place orders, fetch data, or read OHLC. The upstream
**Feature Builder** owns raw data; MIE consumes the frozen store and writes derived features under
`session.*` and (via `snapshot_to_features()`) `market.*`.

See `MIE_BUILD_SPEC_v4.md` in the sibling `nifty_paper_trader/` directory for the authoritative
contract.

## Install

```bash
pip install -e ".[dev]"
```

## Quickstart

The snippet below is the runnable file [`examples/quickstart.py`](examples/quickstart.py) — the
test suite executes it verbatim to guarantee the README stays in sync.

```python
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from mie import MarketIntelligenceEngine, NamespaceOwner, snapshot_to_features
from mie.contracts import MarketInputs
from mie.config import load_asset_profile
from mie.feature_store import RAW_NAMESPACES, InMemoryFeatureStore

REPO = Path(".")  # adjust to your checkout

engine = MarketIntelligenceEngine.default(
    config_path=REPO / "config" / "mie_default.yaml",
    asset_profile_path=REPO / "config" / "assets" / "nifty.yaml",
)

# Hand-build a frozen store. In production the Feature Builder does this.
store = InMemoryFeatureStore()
with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
    store.set("daily.close",  [100.0 + i * 0.05 for i in range(220)])
    store.set("hourly.close", [200.0 + i * 0.05 for i in range(70)])
    store.set("hourly.adx", 22.0)
    store.set("hourly.adx_slope", 0.3)
    store.set("hourly.atr", 0.6)
    store.set("hourly.ema9", 202.0)
    store.set("hourly.ema20", 201.5)
    store.set("hourly.ema50", 200.5)
    store.set("hourly.rsi", 58.0)
    store.set("tf15.close", [200.0 + i * 0.05 for i in range(45)])
    store.set("tf15.vwap_cross_count", 1)
    store.set("tf5.close",  [200.0 + i * 0.02 for i in range(45)])
    store.set("external.breadth", 0.7)
for ns in RAW_NAMESPACES:
    store.freeze(ns)

profile = load_asset_profile(REPO / "config" / "assets" / "nifty.yaml")
snapshot = engine.evaluate(MarketInputs(
    snapshot_id="quickstart-1",
    sequence=0,
    session_id="quickstart",
    timestamp=datetime(2026, 1, 7, 11, 15, tzinfo=ZoneInfo("Asia/Kolkata")),
    asset=profile,
    store=store,
    previous_snapshot=None,
))

print(f"regime          = {snapshot.market_regime.value}")
print(f"session_phase   = {snapshot.session_phase.value}")
print(f"trade_allowed   = {snapshot.trade_allowed}")
print(f"confidence      = {snapshot.confidence}")
print(f"market_quality  = {snapshot.market_quality}")
print(f"top strategies  = {[s.strategy for s in snapshot.recommended_strategies[:3]]}")

# Publish MIE's decisions back to the store as `market.*` features.
with store.as_writer(NamespaceOwner.MIE_PUBLISH):
    store.set_many(snapshot_to_features(snapshot))
```

## Published contract

- **JSON schema:** [`docs/schemas/market_snapshot.schema.json`](docs/schemas/market_snapshot.schema.json)
  — kept in sync with `MarketSnapshot` by an automated test.
- **Golden fixtures:** [`tests/golden/`](tests/golden/) — checked-in JSON produced by five
  distinct fixture days (trend-up, trend-down, range, gap-and-fail, expiry-Thursday).
  Regenerate with `pytest --update-goldens` and commit with a rationale.

## Milestone status

- [x] **M0** — Bootstrap: repo layout, contract models, config loader, DI Protocols
- [x] **M1** — Market Feature Store: `InMemoryFeatureStore`, ownership + freeze enforcement, `snapshot()`, `export_json`/`export_dataframe`, full validation, YAML fixture builder
- [x] **M2** — Price analyzers: Context, Session (writes `session.*`), Trend, Volatility, Structure. Rule-based, config-driven, zero hardcoded thresholds.
- [x] **M3** — Regime classifier (all 11 `MarketRegime` values reachable) + Transition detector (all 9 `RegimeTransition` values reachable; `NONE` when `previous_snapshot is None`).
- [x] **M4** — Confidence + Market Quality scorers with config-weighted aggregation. Both failure modes (low-quality/high-confidence and high-quality/low-confidence) reachable and correctly produce `trade_allowed=False`.
- [x] **M5** — Declarative strategy recommender: safe expression evaluator against store keys, five seeded profiles (CE_MOMENTUM / PE_MOMENTUM / ORB / MEAN_REVERSION / OPTION_SELLING). Grep-checked: no strategy names in `src/`.
- [x] **M6** — `RuleRiskRecommender`, full `evaluate()` pipeline, `default()` factory. Fixture-store → complete valid `MarketSnapshot`; `trade_allowed=False` snapshots have zeroed governance fields; `snapshot_to_features` writes exactly the documented `market.*` keys.
- [x] **M7** — Golden fixtures (5 days), executable quickstart, published `MarketSnapshot` JSON schema, ≥ 90% coverage gate green in CI.
- [x] **M1 trace extension (v0.2.0)** — additive: `LayerResult.features_read` + `.contributions`, new `mie.trace` module with `EvaluationTrace`/`LayerTrace`, `MarketIntelligenceEngine.evaluate_traced()`. `evaluate()` unchanged and byte-compatible. Every analyzer declares its `features_read`; drift test enforced per analyzer.

## Running tests

```bash
pytest                    # full suite
pytest --update-goldens   # regenerate tests/golden/*.json — commit with a rationale
```
