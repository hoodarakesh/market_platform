# Market Benchmark

The canonical validation dataset for the Market Intelligence Engine (MIE).
Every future MIE version, strategy, and regression test is evaluated
against the sessions curated here. **Human-reviewed ground truth is the
source of truth** — the Ground Truth Assistant (`benchmark_lab`) only
proposes an initial draft to accelerate curation; it never decides.

## Layout

```
market_benchmark/
├── index.yaml              # derivable from sessions/ -- rebuild with `benchmark reindex`
├── sessions/
│   └── <INSTRUMENT>-<YYYY-MM-DD>/
│       ├── metadata.yaml       # curated categorization + lineage
│       ├── ground_truth.yaml   # the human-reviewed (or draft) label set
│       ├── validation.yaml     # populated by later PRs (Aggregate Metrics Analyzer)
│       ├── replay.json         # ReplayResult from MRE
│       ├── replay_knowledge.json
│       └── history/            # archived prior revisions (reviewed sessions only)
├── reports/                 # populated by later PRs
└── exports/                 # populated by later PRs
```

## Rules

- Ground truth is created only through human review. A session with
  `_status: draft_needs_review` in `ground_truth.yaml` is **not** part of
  the benchmark — it's invisible to `index.yaml` and excluded from every
  metric until a human reviews it (`benchmark review <session_id>`).
- A reviewed session is immutable. Any change bumps `_revision` and
  archives the previous version to `history/rev-<n>.yaml`.
- `index.yaml` is always derivable from `sessions/` — never hand-edit it;
  run `benchmark reindex` if it's ever missing or looks stale.
- Session status (`LOCKED`, `DEPRECATED`, ...) follows the transition table
  in `benchmark_lab`'s build spec. `benchmark lock`/`unlock`/`deprecate`
  are the only ways to change it.

## Curating a session

See `benchmark_lab/README.md` and `scripts/README.md` for the full CLI
reference. Short version:

```bash
benchmark add NIFTY 2026-06-17          # replay + draft + opens $EDITOR for review
benchmark review NIFTY-2026-06-17       # re-open an existing session for review
benchmark list                          # browse the dataset
benchmark show NIFTY-2026-06-17
benchmark stats
```
