"""``ReplayContext`` (§7) — threaded through every pipeline stage.

Replaces ad-hoc parameter lists. Analogous to a request context in a web
server. Rules from the spec:

- Every subsystem receives ``ReplayContext`` explicitly. No globals, no
  singletons, no thread-locals.
- Context is mutable but only within the pipeline stage that owns a given
  field. Ownership is documented per field below.
- On ``pause()`` / ``stop()``, context is JSON-serializable for resume.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from mie.contracts import MarketSnapshot
from mie.feature_store import MarketFeatureStore
from pydantic import BaseModel, ConfigDict, Field

from .contracts import ReplayBenchmarks, ReplayHealthReport, ReplaySummary


class ReplayContext(BaseModel):
    """Per-replay mutable state carried across pipeline stages.

    Ownership per field:

    - ``replay_id``, ``session_id``, ``instrument`` — set at engine start; frozen thereafter.
    - ``sequence`` — incremented only by the pipeline (``process_candle``).
    - ``current_time`` — advanced only by the pipeline.
    - ``previous_snapshot`` — written only by the pipeline after each candle.
    - ``previous_store`` — written by the pipeline only when
      ``ReplayConfig.store_stores`` is True; ``None`` otherwise.
    - ``running_summary`` — updated by summary aggregation only.
    - ``running_health`` — updated by health checks only.
    - ``running_benchmarks`` — updated by ``benchmarks.stage(...)`` only.
    - ``warnings`` / ``errors`` — append-only from any stage.
    - ``metadata`` — free-form (e.g., strategy state handle).
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    replay_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    instrument: str = Field(min_length=1)

    sequence: int = Field(default=0, ge=0)
    current_time: datetime | None = None

    previous_snapshot: MarketSnapshot | None = None
    previous_store: MarketFeatureStore | None = None

    running_summary: ReplaySummary = Field(default_factory=ReplaySummary)
    running_health: ReplayHealthReport = Field(default_factory=ReplayHealthReport)
    running_benchmarks: ReplayBenchmarks = Field(default_factory=ReplayBenchmarks)

    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


__all__ = ["ReplayContext"]
