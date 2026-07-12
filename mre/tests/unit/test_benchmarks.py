"""M4 acceptance: benchmarks are recorded per stage and never influence
snapshot content — they're purely observational bookkeeping on ``ctx``."""

from __future__ import annotations

import time as _time

from mre.context import ReplayContext
from mre.engine import benchmarks


def _ctx() -> ReplayContext:
    return ReplayContext(replay_id="r", session_id="s", instrument="fixture")


def test_stage_records_a_single_call() -> None:
    ctx = _ctx()
    with benchmarks.stage(ctx, "feature_build"):
        pass

    stage_names = [s.stage for s in ctx.running_benchmarks.stages]
    assert stage_names == ["feature_build"]
    entry = ctx.running_benchmarks.stages[0]
    assert entry.calls == 1
    assert entry.total_us >= 0
    assert entry.max_us == entry.total_us
    assert entry.p50_us == entry.total_us


def test_stage_accumulates_across_multiple_calls() -> None:
    ctx = _ctx()
    for _ in range(5):
        with benchmarks.stage(ctx, "mie_evaluate"):
            pass

    entry = next(s for s in ctx.running_benchmarks.stages if s.stage == "mie_evaluate")
    assert entry.calls == 5
    assert entry.max_us >= entry.p50_us
    assert entry.p99_us >= entry.p95_us >= entry.p50_us


def test_distinct_stage_names_tracked_independently() -> None:
    ctx = _ctx()
    with benchmarks.stage(ctx, "feature_build"):
        pass
    with benchmarks.stage(ctx, "mie_evaluate"):
        pass

    names = {s.stage for s in ctx.running_benchmarks.stages}
    assert names == {"feature_build", "mie_evaluate"}
    for s in ctx.running_benchmarks.stages:
        assert s.calls == 1


def test_stage_records_timing_even_when_block_raises() -> None:
    ctx = _ctx()
    try:
        with benchmarks.stage(ctx, "feature_build"):
            raise ValueError("boom")
    except ValueError:
        pass

    entry = next(s for s in ctx.running_benchmarks.stages if s.stage == "feature_build")
    assert entry.calls == 1


def test_percentiles_reflect_a_slow_outlier() -> None:
    ctx = _ctx()
    for _ in range(9):
        with benchmarks.stage(ctx, "slow_then_fast"):
            pass
    with benchmarks.stage(ctx, "slow_then_fast"):
        _time.sleep(0.02)  # deliberately the slowest call in the sample set

    entry = next(s for s in ctx.running_benchmarks.stages if s.stage == "slow_then_fast")
    assert entry.calls == 10
    assert entry.max_us >= 20_000  # the sleep(0.02) call dominates max
    assert entry.p50_us < entry.max_us  # the other 9 fast calls pull p50 down
