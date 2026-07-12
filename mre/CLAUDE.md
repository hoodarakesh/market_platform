# CLAUDE.md — Market Replay Engine

Authoritative spec: `../nifty_paper_trader/MRE_BUILD_SPEC_v2.md`. If this file
disagrees, the spec wins. Guardrails below mirror the spec-dir CLAUDE.md and
are enforced by tests / CI grep guards.

**Deviation from spec §3:** Python `>=3.10` (spec pins `>=3.11`). Server has
Python 3.10.12 only; same relaxation approved for MIE. All modules use
`from __future__ import annotations`. Do NOT use 3.11-only syntax.

**Build/test environment:** all execution runs on
`rakesh@150.241.244.252:/home/rakesh/market_platform/mre`. This project is now mirrored to the laptop as well (see the umbrella market_platform/ root); the server remains the source of truth for running tests.

---

## Prime directive

Every replay run must be **deterministic** and **point-in-time correct**. If a
change threatens either, stop and ask before proceeding. Both are correctness
properties, not preferences.

## Hard rules (each has a CI grep guard)

1. **No wall clock outside `src/mre/clock.py`.** No `datetime.now()`,
   `datetime.utcnow()`, `time.time()`, `time.monotonic()` anywhere else in
   `src/mre/`.
2. **No randomness without a seeded generator.** No bare `random.*`, no
   `np.random.*` without a seed derived from `(session_id, sequence)`.
3. **No strategy names in `src/mre/`** (or `src/mie/`). No `CE_MOMENTUM`,
   `PE_MOMENTUM`, `ORB`, etc. as string literals or identifiers. Strategy
   identity lives in `strategies.yaml` only.
4. **No BUY / SELL / ORDER / EXECUTE tokens** in `src/`. If your code names
   an action a broker would take, it's in the wrong repo.
5. **`feature_builder/` imports are restricted.** stdlib, numpy, pandas, and
   `mie.feature_store` only. No `mre.engine`, `mre.timeline`, `mre.report`,
   `mre.trace`.
6. **Asset names do not appear in `src/`.** Not `NIFTY`, `BANKNIFTY`, `SENSEX`.
   Asset identity comes from `AssetProfile` loaded from `config/assets/*.yaml`.

## Point-in-time correctness

At `as_of = T`, only data with `timestamp ≤ T` may enter the store. Ever.
Repository queries filter server-side. Indicators computed for `as_of = T`
must yield identical values whether or not T+1 rows exist. Today's daily bar
is **not** included in `daily.*` until session close.

## Store discipline

- **New `MarketFeatureStore` per candle.** Never reuse across candles.
- **Raw namespaces frozen before MIE.** `daily`, `hourly`, `tf15`, `tf5`,
  `external`, `option_chain`, `_meta`.
- `evaluate_traced()` writes only to `session.*`. `market.*` is written
  exclusively by `snapshot_to_features()`, and only when
  `publish_market_features=True` in `ReplayConfig`.

## Contract discipline

- `snapshot_id` deterministic from `(instrument, timestamp)`. Never `uuid4()`.
- Every `LayerResult` populates `reasons` when it influences regime,
  confidence, or quality.
- `MarketSnapshot(trade_allowed=True)` with fewer than 3 reasons fails a
  unit test.
- `ReplayHealthReport.{point_in_time_violations, frozen_namespace_violations,
  future_leakage_incidents}` must be zero on every valid replay.

## Milestone discipline

- One branch per milestone. Do not open work on M(n+1) until Mn acceptance
  passes.
- **MRE M1 is a separate PR to the `mie` repo.** Merge there first, cut a
  version, then bring MRE against that version.
- Do not preemptively implement features from later milestones.
