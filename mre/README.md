# MRE — Market Replay Engine

Deterministic, point-in-time-correct replay of historical trading sessions
through the **Market Intelligence Engine** (`mie`). MRE is the debugging
surface, the validation harness, and the training-data generator for the
platform.

Full spec: `MRE_BUILD_SPEC_v2.md` in the sibling `nifty_paper_trader/` directory.
Guardrails: [CLAUDE.md](CLAUDE.md).

## Install

MRE depends on `mie`. Install both editable from their sibling checkouts:

```bash
python3.10 -m venv .venv
.venv/bin/pip install -e ../mie          # provides `mie`
.venv/bin/pip install -e ".[dev]"                    # installs `mre` + dev tools
```

## Non-negotiables (see [CLAUDE.md](CLAUDE.md) for the full list)

- Every replay run is **deterministic** and **point-in-time correct**.
- No wall clock outside `src/mre/clock.py`.
- No strategy names or asset names in `src/mre/`.
- Every raw namespace is frozen before MIE sees the store.
- `evaluate_traced()` writes only to `session.*`; `market.*` is published by
  the caller via `snapshot_to_features()`.

## Milestone status

- [x] **M0** — Bootstrap: contracts, config loader, ReplayClock, StrategyPlugin Protocol, wall-clock grep guard
- [x] **M1** — MIE trace extension merged into `mie` v0.2.0 (`evaluate_traced()`, `LayerResult.features_read`/`.contributions`, `mie.trace.EvaluationTrace`)
- [x] **M2** — Historical Data Repository (SQLite; reads `option_history.db`): Protocol + `SqliteHistoricalRepository`, PIT-enforced `iter_candles` / `get_candles` / `get_candle_at`, holidays, `trading_days`, read-only connection (URI + `PRAGMA query_only`), fixture DB covering NIFTY / BANKNIFTY / SENSEX / VIX
- [x] **M3** — Feature Builder + Dependency Graph: indicator library (EMA/ADX/ATR/RSI/VWAP/range%), session-anchored `alignment.py` with the "no daily bar until close" PIT rule, `_meta.*` provenance (additive `mie` v0.2.1 change), `DefaultFeatureBuilder`, static `FeatureDependencyGraph` (no cycles; every `market.*` reachable from raw)
- [x] **M4** — Single-candle / STEP replay + Manifest + Benchmarks: `process_candle` pipeline threading `ReplayContext`, `deterministic_id(instrument, t)`, `ReplayEngine.run_single_candle()` / `.step()`, per-stage benchmarking via `engine/benchmarks.py`, manifest built at engine construction. Reconciled `mre.contracts` to re-export MIE M1's real `EvaluationTrace`/`LayerTrace` instead of the M0 local placeholder.
- [x] **M5** — Full-session / TIME_RANGE modes + Health Report + Diffs: `ReplayEngine.run_time_range()` / `.run_full_session()` (holiday-aware, resumable), `pause()`/`resume()`/`stop()`/`reset()` lifecycle, `ReplayHealthReport` populated during replay (missing candles, bad rows, degraded snapshots, violation injection via a leaky fake builder), `report/summary.py` (`ReplaySummary` aggregation), `timeline/diff.py` (`SnapshotDiff` from trace contributions, material-change thresholds), `ReplayResult.equals_ignoring_timing()` (excludes timing *and* pause/resume lifecycle events)
- [x] **M6** — Time Travel + Bookmarks: `ReplayEngine.seek(t)` (pure lookup when already processed, fast-forwards via `run_time_range()`'s own resume logic otherwise — same-pipeline guarantee makes seeking from a fresh engine equal to seeking after an arbitrary step sequence), `engine/state.py::TimeTravelState` (current_time, sequence, snapshot, store, decision_trace, bookmark), `engine/bookmarks.py::BookmarkStore` (`bookmark()`/`bookmarks()`/`goto_bookmark()`, optional JSON persistence at `config.bookmarks_path`, survives `reset()`), optional per-candle feature-store history when `store_stores=True` (`store_at(t)`). Bookmarks never touch `ReplayTimeline` by design, so replay output is provably unaffected by whatever bookmarks either run placed.
- [x] **M7** — Continuous mode + Exporters + Knowledge: `engine/session.py::run_continuous()` (one fresh `ReplayEngine` per session date, one `ReplayResult` + one `ReplayKnowledge` per tradeable date, plus a candle-count-weighted `combined_summary` across the range), `report/knowledge.py::build_knowledge()` (regime/volatility shares, confidence dynamics, `false_breakouts`/`exhaustion_signals`/`reversal_signals`/`news_event_candles` read straight off `MarketRegime` values — no threshold needed), config-driven `session_class`/`market_summary` classifier (`config/mre_default.yaml::knowledge.session_classes`, ordered rules, first match wins), `export/` — JSON (full `ReplayResult`, exact round trip via pydantic), CSV/Parquet (timeline snapshots; convenience columns for filtering plus a `snapshot_json` column that round-trips every nested field losslessly)
- [x] **M8** — Replay Comparison: `compare/comparison.py::ReplayComparison(a, b)` — `a` is the baseline, `b` the variant, every delta metric is `b - a`. `alignment()` (`same_session` only when instrument *and* session date match — the only case where pairing snapshots by timestamp is meaningful), `trend_detection_delay()` / `divergence_points()` return `None`/`[]` outside that case rather than comparing unrelated clock times. `regime_stability_delta()`, `confidence_stats_delta()`, `quality_stats_delta()`, `strategy_ranking_delta()` (top-pick share per candle), `transition_rate_delta()` all compute regardless of alignment since they're count/rate-based, not time-anchored. `divergence_points(min_severity=20)` scores each shared-timestamp `SnapshotDiff` via a config-driven weighted sum (`config/mre_default.yaml::compare`) — no hardcoded thresholds. `summary() -> ComparisonSummary`, `export(path, fmt="json"|"csv"|"html")`. Verified against a real MIE config mutation (ADX thresholds pushed out of [0,100] range) on a dedicated long-history fixture DB (daily-only backfill past the 210-bar degradation guard, real minute bars for the ~15 days the resampled intraday timeframes need) — confirms the acceptance criterion literally, not just against hand-built snapshots.
- [x] **M9** — Golden + hardening + docs: `tests/golden/replay_result_{trend,holiday}_session.json` (checked-in behavioral snapshots — summary + health + full snapshot sequence, deliberately *not* a raw `ReplayResult` export so unrelated provenance-metadata changes can't spuriously fail the regression) with a live-MIE regression test; performance smoke test with a soft floor (warns) and a generous hard floor (fails) on `snapshots_per_second`; wired up `ReplayBenchmarks.wall_duration_ms`/`.peak_rss_mb`/`.snapshots_per_second`, which had been defined since M0 but never actually populated by the engine; `docs/schemas/{replay_result,replay_knowledge,evaluation_trace}.schema.json` published with drift tests; a self-contained, runnable README end-to-end example verified by a test that extracts and executes the exact code block. Shared the M8 long-history fixture-DB helper (`tests/fixtures/long_history.py`, session-scoped in `conftest.py`) across the comparison, golden, and performance tests instead of duplicating it. Full suite: 351 tests, 97% coverage, ruff clean.

## End-to-end example

Self-contained — builds a small synthetic `option_history.db` via the same
fixture helper the test suite uses, so it runs with no external data. Swap
in a real DB path and `AssetProfile` (loaded from `config/assets/nifty.yaml`)
for an actual replay; a single day of fixture data will trip MIE's
short-history degradation guard (see `tests/unit/test_golden.py` for an
example against a long-history fixture that doesn't).

```python
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from mie import MarketIntelligenceEngine
from mie.contracts import AssetProfile
from mre.compare import ReplayComparison
from mre.contracts import ReplayConfig
from mre.engine import ReplayEngine
from mre.export import export_result_json
from mre.feature_builder import DefaultFeatureBuilder
from mre.repository import SqliteHistoricalRepository
from tests.fixtures.repository_db import NIFTY, build_fixture_db

IST = ZoneInfo("Asia/Kolkata")
SESSION_DATE = date(2026, 1, 8)

db_path = Path("/tmp/mre_readme_demo.db")
build_fixture_db(db_path, session_dates=[SESSION_DATE])

nifty_profile = AssetProfile(
    symbol="NIFTY", exchange="NSE", instrument_type="INDEX", lot_size=50,
    tick_size=0.05, currency="INR", session_open=time(9, 15), session_close=time(15, 30),
    pre_open_start=time(9, 0), expiry_weekday="THURSDAY", timezone="Asia/Kolkata",
)

repo = SqliteHistoricalRepository(db_path)
builder = DefaultFeatureBuilder(
    session_open=nifty_profile.session_open, session_close=nifty_profile.session_close
)
mie_engine = MarketIntelligenceEngine.default(
    config_path=Path("../mie/config/mie_default.yaml"),
    asset_profile_path=Path("../mie/config/assets/nifty.yaml"),
)

engine = ReplayEngine(
    config=ReplayConfig(
        replay_id="demo-replay",
        session_id="demo-session",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=SESSION_DATE,
    ),
    repository=repo,
    feature_builder=builder,
    mie_engine=mie_engine,
    database_path=db_path,
)

result = engine.run_full_session()
print(f"{result.summary.total_candles} candles, health score {result.health.replay_health_score}")

# Diff two candles a few minutes apart.
diff = engine.diff(
    datetime(2026, 1, 8, 9, 15, tzinfo=IST),
    datetime(2026, 1, 8, 9, 20, tzinfo=IST),
)
print(f"{len(diff.snapshot_changes)} scalar fields changed between 09:15 and 09:20")

# Compare this run against itself -- zero divergence, by construction.
cmp = ReplayComparison(result, result)
assert cmp.alignment() == "same_session"
assert cmp.divergence_points() == []

# Export the full result -- round-trips losslessly via mre.export.import_result_json.
export_result_json(result, Path("/tmp/mre_readme_demo_result.json"))

repo.close()
db_path.unlink()
```

## Running tests

```bash
.venv/bin/pytest
```
