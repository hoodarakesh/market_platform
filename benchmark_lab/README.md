# benchmark_lab

Benchmark dataset manager, curation CLI, and Ground Truth Assistant for the
**Market Benchmark** (`market_benchmark/`) — the canonical validation
dataset for MIE.

## Install

```bash
python3.10 -m venv .venv
.venv/bin/pip install -e ../mie          # provides `mie`
.venv/bin/pip install -e ../mre      # provides `mre`
.venv/bin/pip install -e ../platform_contracts        # provides `platform_contracts`
.venv/bin/pip install -e ".[dev]"
```

## Non-negotiables (see `CLAUDE.md`)

- Ground truth is created only through human review.
- The Ground Truth Assistant never imports or executes any MIE code.
- Draft sessions must never be included in benchmark metrics.
- Every reviewed session is immutable; modifying one bumps `_revision` and
  archives the previous version.
- `index.yaml` is always derivable from session files (`benchmark reindex`).
- No wall clock outside `clock.py`.
- All file writes are atomic (tmp-then-rename).

## CLI

```bash
benchmark add NIFTY 2026-06-17
benchmark review NIFTY-2026-06-17
benchmark list
benchmark show NIFTY-2026-06-17
benchmark stats
benchmark lock / unlock / deprecate / remove / reindex
```

See `scripts/README.md` (repo root) for the full curation workflow.

## Running tests

```bash
.venv/bin/pytest
```
