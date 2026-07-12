"""Per-stage benchmark recording (§13.3).

``stage(ctx, name)`` times a block using ``ReplayClock.monotonic_ns()`` (the
only monotonic-timer call in this module — never the wall clock) and folds
the sample into ``ctx.running_benchmarks.stages``. Timings never influence
snapshot content; they're purely observational.

Raw per-call samples accumulate in ``ctx.metadata`` under a reserved key so
percentiles can be recomputed from the full history without adding a field
to ``ReplayContext`` beyond what §7 documents. ``metadata`` is explicitly
documented there as a free-form slot.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from ..clock import ReplayClock
from ..contracts import StageBenchmark

if TYPE_CHECKING:
    from ..context import ReplayContext

_SAMPLES_KEY = "_benchmark_samples_us"


@contextmanager
def stage(ctx: ReplayContext, name: str) -> Iterator[None]:
    """Time one pipeline stage and fold the sample into ``ctx.running_benchmarks``."""
    clock = ReplayClock()
    start_ns = clock.monotonic_ns()
    try:
        yield
    finally:
        elapsed_us = (clock.monotonic_ns() - start_ns) // 1_000
        _record(ctx, name, elapsed_us)


def _record(ctx: ReplayContext, name: str, elapsed_us: int) -> None:
    samples_by_stage: dict[str, list[int]] = ctx.metadata.setdefault(_SAMPLES_KEY, {})
    samples = samples_by_stage.setdefault(name, [])
    samples.append(elapsed_us)

    updated = _stage_benchmark(name, samples)
    stages = [s for s in ctx.running_benchmarks.stages if s.stage != name]
    stages.append(updated)
    ctx.running_benchmarks.stages = stages


def _stage_benchmark(name: str, samples: list[int]) -> StageBenchmark:
    return StageBenchmark(
        stage=name,
        calls=len(samples),
        total_us=sum(samples),
        p50_us=_percentile(samples, 50),
        p95_us=_percentile(samples, 95),
        p99_us=_percentile(samples, 99),
        max_us=max(samples),
    )


def _percentile(samples: list[int], pct: int) -> int:
    """Nearest-rank percentile — simple, deterministic, no interpolation."""
    if not samples:
        return 0
    ordered = sorted(samples)
    rank = math.ceil(pct / 100.0 * len(ordered)) - 1
    rank = max(0, min(rank, len(ordered) - 1))
    return ordered[rank]


def peak_rss_mb() -> int:
    """Peak resident set size in MB, best-effort — 0 if unavailable (e.g.
    Windows, which has no ``resource`` module).

    Not a time read, so it doesn't need to route through ``ReplayClock``
    (the wall-clock guard only forbids ``datetime``/``time.*`` calls) — but
    it's exactly the same "observational, never influences snapshot
    content" category as the rest of this module.
    """
    try:
        import resource
    except ImportError:  # pragma: no cover - POSIX-only stdlib module
        return 0
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux reports KB; macOS reports bytes.
    divisor = 1024 * 1024 if sys.platform == "darwin" else 1024
    return int(raw / divisor)


__all__ = ["stage", "peak_rss_mb"]
