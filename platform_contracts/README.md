# platform_contracts

Small, dependency-free schemas and enums shared across the platform. No
runtime logic — just pydantic models and enums that multiple packages
(`benchmark_lab`, the future Strategy Research Lab) need to agree on.

## Install

```bash
python3.10 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Contents

- `strategy_maturity.py` — `StrategyMaturity` lifecycle enum (not consumed
  yet; ships ahead of the Strategy Research Lab to avoid a later refactor).
- `ground_truth.py` — `GroundTruth` (the reviewed label for one benchmark
  session), `GroundTruthStatus`, `MarketType`, `Difficulty`.
- `benchmark.py` — `BenchmarkStatus`, `is_valid_transition`,
  `BenchmarkMetadata`, `ValidationRecord`, `BenchmarkIndexEntry`,
  `BenchmarkIndex`.

## Running tests

```bash
.venv/bin/pytest
```
