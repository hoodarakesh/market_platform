# CLAUDE.md — MIE working notes

Authoritative spec: `../nifty_paper_trader/MIE_BUILD_SPEC_v4.md`. If this file disagrees, the spec wins.

**Deviation from spec §3:** Python `>=3.10` (spec pins `>=3.11`). The build server runs Python 3.10.12 only; user approved the relaxation in the M0 kickoff. All modules use `from __future__ import annotations` so PEP 604 unions stay legal. Do NOT use 3.11-only syntax (`Self`, PEP 695 `type` aliases, `tomllib`, `ExceptionGroup`).

**Build/test environment:** all execution runs on `rakesh@150.241.244.252:/home/rakesh/market_platform/mie`. Local edits are synced via `rsync` before running tests.

## Non-negotiables

- MIE never sees OHLC DataFrames. Analyzers read from `MarketFeatureStore` only.
- Raw namespaces (`daily`, `hourly`, `tf15`, `tf5`, `external`, `option_chain`) are frozen before `evaluate()` runs. MIE may not write to them.
- `evaluate()` writes only `session.*`. `market.*` is written exclusively by `snapshot_to_features()` — not from inside `evaluate()`.
- No strategy names in `src/` (grep-checked in CI at M5).
- No hardcoded numeric thresholds inside analyzers — everything comes from config (grep-checked at M2).
- Determinism: same store + same config + same previous_snapshot ⇒ byte-identical `MarketSnapshot` JSON.
- Degradations (short series, NaN last-value, missing raw keys) produce a valid degraded snapshot (`UNKNOWN` regime, `trade_allowed=False`, `confidence=0`, `market_quality=0`) — never an exception.
- Invalid YAML config fails at load time, not at `evaluate()` time.

## Layer order (fixed)

1 Context → 1.5 Session (writes `session.*`) → 2 Trend → 3 Volatility → 4 Structure → 5 Regime → 5b Transition → 6a Confidence → 6b Quality → 7 Strategy → 8 Risk.

## Namespace ownership

| Prefix | Owner | Nature |
|---|---|---|
| `daily.*`, `hourly.*`, `tf15.*`, `tf5.*` | Feature Builder | Raw |
| `external.*` | Feature Builder | Raw |
| `option_chain.*` | Feature Builder | Raw |
| `session.*` | MIE SessionAnalyzer | Derived (in `evaluate()`) |
| `market.*` | MIE `snapshot_to_features()` | Derived (post `evaluate()`) |
| `strategy.*`, `learning.*` | Downstream engines | Not written by MIE |
