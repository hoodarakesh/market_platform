# Future Roadmap

This PR (`market_benchmark`: dataset manager, curation CLI, ground truth
assistant) intentionally stops at benchmark dataset **creation**. The
following is explicitly out of scope here and will land as independent,
later PRs.

- **PR-2 — Aggregate Metrics Analyzer.** Reads the benchmark dataset,
  populates `validation.yaml` per session, produces detection delay,
  false-trend %, regime stability, confidence calibration, market quality
  accuracy. Drives the `CURATED -> VALIDATED` transition (defined in
  `platform_contracts.benchmark.BenchmarkStatus` today, but nothing in this
  PR ever produces it).
- **PR-3 — MIE Regression Report.** Compares two MIE versions against the
  benchmark dataset. Emits improvements and regressions per KPI. Wired into
  CI.
- **PR-4 — Strategy Research Lab.** Runs strategy plugins against the
  benchmark dataset. Consumes `StrategyMaturity` from `platform_contracts`
  (shipped in this PR, unused until then).
- **PR-5 — Strategy Engine.** Orchestration layer for approved strategies
  only.

## Notes for whoever picks up PR-2

A few judgment calls made in this PR that PR-2 should be aware of:

- **`unlock` always restores to `CURATED`**, not whatever status preceded
  the lock. The status model table specifies "`LOCKED -> Any` (requires
  unlock --reason)" without defining what "Any" resolves to, and
  `BenchmarkMetadata` has no field recording the pre-lock status. Forcing
  `CURATED` (rather than guessing `VALIDATED`) means an unlocked session
  always needs re-validation, which seemed like the safer default. If PR-2
  wants unlock to restore the exact prior status, add a
  `_status_before_lock` field to `metadata.yaml` and thread it through
  `BenchmarkManager.lock()`/`.unlock()`.
- **`categories` are auto-derived**, not a CLI flag: `[market_type.lower()]`
  plus `"expiry"` when the session falls on the asset's expiry weekday. The
  spec's own example (`categories: [trend_up, expiry]`) matches this
  exactly, but there's no way to attach an arbitrary human tag today. If
  that's needed, it's a small addition to `benchmark review`.
- **`deprecate` bypasses the lock** (works on a `LOCKED` session directly,
  per the status table's "Any -> DEPRECATED" row) but `remove` does not — a
  `LOCKED` session must be unlocked before its directory can be deleted.
  These are deliberately different: deprecation is a status flip, removal
  is destructive.
- **Reindex demotes `VALIDATED -> CURATED`** automatically whenever a
  session's stored `dataset_version` (in `metadata.yaml`) differs from the
  currently configured one (`benchmark_lab_config.yaml::lineage.dataset_version`).
  This means bumping `dataset_version` for an unrelated reason will
  silently demote every previously-validated session on the next
  `benchmark reindex` — intentional per the status table, but worth
  flagging since PR-2 is what actually re-validates them.
