"""Enums + pydantic v2 models that define MRE's public contract (§9).

Models that leave the engine boundary (``ReplayManifest``, ``ReplaySnapshot``
in the timeline, ``Bookmark``, ``ReplayKnowledge``, ``DecisionTrace``,
``SnapshotDiff``) are ``frozen`` so downstream code can't mutate them.

Cross-package types imported from ``mie``:

- ``MarketSnapshot`` — the per-candle output MRE persists in
  ``ReplayTimeline.snapshots``.
- ``MarketFeatureStore`` — held on ``ReplayContext`` when
  ``ReplayConfig.store_stores`` is True.
- ``AssetProfile`` — instrument-level constants, loaded from
  ``mie/config/assets/*.yaml``.
- ``MarketRegime``, ``SessionPhase``, ``Volatility`` — used in
  ``ReplayKnowledge`` for regime shares, volatility profile, etc.
- ``EvaluationTrace``, ``LayerTrace`` — MIE M1's trace models, re-exported
  here for backward compatibility with M0 call sites (see §12 note below).
"""

from __future__ import annotations

from datetime import date, datetime, time
from enum import Enum
from pathlib import Path
from typing import Any

from mie.contracts import (
    AssetProfile,
    MarketRegime,
    MarketSnapshot,
    SessionPhase,
    Volatility,
)
from mie.trace import EvaluationTrace, LayerTrace
from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------------------------------------------------------------------------
# Enums (§9)
# ---------------------------------------------------------------------------


class ReplayMode(str, Enum):
    SINGLE_CANDLE = "SINGLE_CANDLE"
    STEP = "STEP"
    TIME_RANGE = "TIME_RANGE"
    FULL_SESSION = "FULL_SESSION"
    CONTINUOUS = "CONTINUOUS"


class ReplayEventKind(str, Enum):
    REGIME_CHANGE = "REGIME_CHANGE"
    TRANSITION = "TRANSITION"
    BOOKMARK = "BOOKMARK"
    WARNING = "WARNING"
    ERROR = "ERROR"
    PAUSED = "PAUSED"
    RESUMED = "RESUMED"
    STOPPED = "STOPPED"
    HEALTH_VIOLATION = "HEALTH_VIOLATION"


class SessionClass(str, Enum):
    TREND_UP_DAY = "TREND_UP_DAY"
    TREND_DOWN_DAY = "TREND_DOWN_DAY"
    RANGE_DAY = "RANGE_DAY"
    VOLATILE_DAY = "VOLATILE_DAY"
    EVENT_DAY = "EVENT_DAY"
    MIXED_DAY = "MIXED_DAY"


# ---------------------------------------------------------------------------
# ReplayConfig (§9.1)
# ---------------------------------------------------------------------------


class ReplayConfig(BaseModel):
    """Everything a replay run needs to know before starting.

    ``instrument`` is a *runtime* value — the actual symbol comes in via
    ``AssetProfile`` at load time. Guardrail #6 forbids asset names as string
    literals in ``src/mre/``, but this field carries a value, not a literal.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    replay_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    instrument: str = Field(min_length=1)
    asset_profile: AssetProfile

    session_date: date
    start_time: time | None = None
    end_time: time | None = None

    mode: ReplayMode = ReplayMode.FULL_SESSION

    # Storage / trace toggles (§8, §12).
    publish_market_features: bool = True
    store_stores: bool = False
    trace_enabled: bool = True
    knowledge_enabled: bool = True

    # Persistence (§11, §22).
    bookmarks_path: Path | None = None
    output_dir: Path | None = None

    # Diff thresholds (§14) — overridden per-run to keep the pipeline pure.
    material_change_relative_pct: float = Field(default=1.0, ge=0.0)
    material_change_absolute: float = Field(default=0.5, ge=0.0)


# ---------------------------------------------------------------------------
# ReplayEvent (§9.2)
# ---------------------------------------------------------------------------


class ReplayEvent(BaseModel):
    """One entry in the chronological event log.

    Events are structured breadcrumbs — regime changes, bookmarks, warnings,
    health-report violations, pause/resume. Payload shape is per-kind and
    documented at the event source.
    """

    model_config = ConfigDict(frozen=True)

    kind: ReplayEventKind
    timestamp: datetime
    sequence: int = Field(ge=0)
    payload: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Decision trace (§12) — MRE-side wrapper
# ---------------------------------------------------------------------------
#
# ``LayerTrace`` / ``EvaluationTrace`` are defined in ``mie.trace`` (MIE M1)
# and re-exported here for backward compatibility with M0 call sites that
# import them from ``mre.contracts`` / top-level ``mre``. M0 originally
# defined a structurally-identical local copy before MIE M1 landed; now
# that it has, ``DecisionTrace.evaluation`` types against the real thing so
# a live ``evaluate_traced()`` result assigns in directly.


class DecisionTrace(BaseModel):
    """MRE wraps ``EvaluationTrace`` with per-candle context (§12.3)."""

    model_config = ConfigDict(frozen=True)

    snapshot_id: str = Field(min_length=1)
    timestamp: datetime
    evaluation: EvaluationTrace


# ---------------------------------------------------------------------------
# Bookmarks (§11)
# ---------------------------------------------------------------------------


class Bookmark(BaseModel):
    """A named point in replay time."""

    model_config = ConfigDict(frozen=True)

    label: str = Field(min_length=1)
    timestamp: datetime
    sequence: int = Field(ge=0)
    note: str = ""
    tags: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Diffs (§14)
# ---------------------------------------------------------------------------


class FieldChange(BaseModel):
    model_config = ConfigDict(frozen=True)

    field: str
    before: Any = None
    after: Any = None


class FeatureChange(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    before: float | None = None
    after: float | None = None
    delta: float | None = None


class LayerContributionChange(BaseModel):
    model_config = ConfigDict(frozen=True)

    layer: str
    contributions_before: dict[str, float] = Field(default_factory=dict)
    contributions_after: dict[str, float] = Field(default_factory=dict)


class SnapshotDiff(BaseModel):
    """Difference between two ``MarketSnapshot`` states + underlying features."""

    model_config = ConfigDict(frozen=True)

    a_timestamp: datetime
    b_timestamp: datetime
    snapshot_changes: list[FieldChange] = Field(default_factory=list)
    feature_changes: list[FeatureChange] = Field(default_factory=list)
    contribution_changes: list[LayerContributionChange] = Field(default_factory=list)
    reasons_added: list[str] = Field(default_factory=list)
    reasons_removed: list[str] = Field(default_factory=list)
    warnings_added: list[str] = Field(default_factory=list)
    warnings_removed: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Reports (§13)
# ---------------------------------------------------------------------------


class ReplaySummary(BaseModel):
    """Business observations — regime distribution, confidence stats, top strategy."""

    session_date: date | None = None
    instrument: str | None = None

    total_candles: int = 0
    trend_up_candles: int = 0
    trend_down_candles: int = 0
    range_candles: int = 0
    other_candles: int = 0

    regime_changes: int = 0
    transitions_detected: int = 0

    avg_confidence: float = 0.0
    max_confidence: int = 0
    min_confidence: int = 100
    avg_quality: float = 0.0

    trade_allowed_pct: float = 0.0
    no_trade_pct: float = 0.0

    top_recommended_strategy: str | None = None
    top_strategy_share_pct: float = 0.0


class ReplayHealthReport(BaseModel):
    """Data quality + correctness. The three violation counters must be zero."""

    # Must be zero on every valid replay — nonzero fails the replay.
    point_in_time_violations: int = Field(default=0, ge=0)
    frozen_namespace_violations: int = Field(default=0, ge=0)
    future_leakage_incidents: list[str] = Field(default_factory=list)

    # Soft data-quality counters — inform the health score, don't fail the run.
    missing_candles: int = Field(default=0, ge=0)
    bad_rows: int = Field(default=0, ge=0)
    holiday_candles_skipped: int = Field(default=0, ge=0)
    unknown_regime_candles: int = Field(default=0, ge=0)
    no_trade_candles: int = Field(default=0, ge=0)
    degraded_snapshots: int = Field(default=0, ge=0)

    missing_features: dict[str, int] = Field(default_factory=dict)
    warnings_by_type: dict[str, int] = Field(default_factory=dict)
    errors_by_type: dict[str, int] = Field(default_factory=dict)

    replay_health_score: int = Field(default=100, ge=0, le=100)


class StageBenchmark(BaseModel):
    """Per-stage timing rollup (§13.3)."""

    model_config = ConfigDict(frozen=True)

    stage: str
    calls: int = Field(default=0, ge=0)
    total_us: int = Field(default=0, ge=0)
    p50_us: int = Field(default=0, ge=0)
    p95_us: int = Field(default=0, ge=0)
    p99_us: int = Field(default=0, ge=0)
    max_us: int = Field(default=0, ge=0)


class ReplayBenchmarks(BaseModel):
    """Wall duration + per-stage timings. Never influences snapshot content."""

    wall_duration_ms: int = Field(default=0, ge=0)
    peak_rss_mb: int = Field(default=0, ge=0)
    snapshots_per_second: float = Field(default=0.0, ge=0.0)
    stages: list[StageBenchmark] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Manifest (§9.6) — provenance
# ---------------------------------------------------------------------------


class ReplayManifest(BaseModel):
    """The "how was this made" record. Embedded in every export."""

    model_config = ConfigDict(frozen=True)

    replay_id: str = Field(min_length=1)
    created_at: datetime
    engine_version: str = Field(min_length=1)
    mie_version: str = Field(min_length=1)
    feature_builder_version: str = Field(min_length=1)
    config_hash: str = Field(min_length=1)
    database_hash: str = Field(min_length=1)
    strategies_config_hash: str | None = None
    git_commit: str | None = None
    python_version: str = Field(min_length=1)
    platform: str = Field(min_length=1)


# ---------------------------------------------------------------------------
# Timeline (§9.3)
# ---------------------------------------------------------------------------


class ReplayTimeline(BaseModel):
    """Ordered snapshots + traces + events for one replay run.

    ``snapshots[i]`` and ``traces[i]`` correspond to the same candle. When
    ``ReplayConfig.trace_enabled`` is False, ``traces`` is empty and the two
    lists are intentionally out of alignment — helpers below check for that.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    session_id: str = Field(min_length=1)
    instrument: str = Field(min_length=1)
    snapshots: list[MarketSnapshot] = Field(default_factory=list)
    traces: list[DecisionTrace] = Field(default_factory=list)
    events: list[ReplayEvent] = Field(default_factory=list)

    @field_validator("traces")
    @classmethod
    def _traces_aligned_if_present(
        cls, v: list[DecisionTrace], info: Any
    ) -> list[DecisionTrace]:
        snapshots = info.data.get("snapshots") or []
        if v and len(v) != len(snapshots):
            raise ValueError(
                f"traces length ({len(v)}) must match snapshots length ({len(snapshots)}) "
                "when traces are present"
            )
        return v

    def snapshot_at(self, t: datetime) -> MarketSnapshot | None:
        for s in self.snapshots:
            if s.timestamp == t:
                return s
        return None

    def trace_at(self, t: datetime) -> DecisionTrace | None:
        for tr in self.traces:
            if tr.timestamp == t:
                return tr
        return None

    def snapshots_between(self, a: datetime, b: datetime) -> list[MarketSnapshot]:
        lo, hi = (a, b) if a <= b else (b, a)
        return [s for s in self.snapshots if lo <= s.timestamp <= hi]

    def regime_changes(self) -> list[tuple[datetime, MarketRegime, MarketRegime]]:
        changes: list[tuple[datetime, MarketRegime, MarketRegime]] = []
        prev: MarketRegime | None = None
        for s in self.snapshots:
            if prev is not None and s.market_regime != prev:
                changes.append((s.timestamp, prev, s.market_regime))
            prev = s.market_regime
        return changes

    def diff(
        self,
        a: datetime,
        b: datetime,
        *,
        material_change_relative_pct: float = 1.0,
        material_change_absolute: float = 0.5,
    ) -> SnapshotDiff:
        """Diff the snapshots (+ traces, if present) at timestamps ``a`` and ``b`` (§14).

        Local import of ``mre.timeline.diff`` — that module imports these
        contract models, so importing it at module load time here would
        create a cycle. ``ReplayEngine.diff()`` calls through to this with
        its own config's material-change thresholds; called standalone, this
        method uses the documented defaults (same as ``DiffConfig``'s).
        """
        from .timeline.diff import diff_snapshots

        snap_a = self.snapshot_at(a)
        snap_b = self.snapshot_at(b)
        if snap_a is None:
            raise ValueError(f"timeline has no snapshot at {a.isoformat()}")
        if snap_b is None:
            raise ValueError(f"timeline has no snapshot at {b.isoformat()}")
        return diff_snapshots(
            snap_a,
            snap_b,
            self.trace_at(a),
            self.trace_at(b),
            material_change_relative_pct=material_change_relative_pct,
            material_change_absolute=material_change_absolute,
        )


# ---------------------------------------------------------------------------
# ReplayResult (§9.4) — the top-level export
# ---------------------------------------------------------------------------


class ReplayResult(BaseModel):
    """Everything a run produces. Persistable, comparable, exportable."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    manifest: ReplayManifest
    config: ReplayConfig
    summary: ReplaySummary
    health: ReplayHealthReport
    benchmarks: ReplayBenchmarks
    knowledge: ReplayKnowledge | None = None
    timeline: ReplayTimeline
    output_paths: dict[str, Path] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    def equals_ignoring_timing(self, other: ReplayResult) -> bool:
        """Content equality that skips timing- and lifecycle-driving fields.

        Two runs of the *same* config/DB legitimately differ in:

        - ``manifest.created_at``, ``benchmarks``, each trace's
          ``elapsed_us``/``total_elapsed_us`` — timing, never substantive.
        - ``PAUSED``/``RESUMED``/``STOPPED`` timeline events — these record
          *how the caller drove the replay* (split into chunks vs. one
          uninterrupted call), not a computed result. A paused-and-resumed
          run must be equal to an uninterrupted one under this method
          precisely because pause/resume adds exactly these events and
          nothing else.
        - Bookmarks (§11) never appear here at all: placing one never
          appends a timeline event or touches any compared field, so two
          runs are equal regardless of what bookmarks either one placed.

        Everything else — snapshots, traces' content, REGIME_CHANGE /
        WARNING / ERROR / HEALTH_VIOLATION events, summary, health, and the
        deterministic manifest hashes — must match exactly.
        """
        if not isinstance(other, ReplayResult):
            return False
        return (
            self.manifest.config_hash == other.manifest.config_hash
            and self.manifest.database_hash == other.manifest.database_hash
            and self.manifest.strategies_config_hash == other.manifest.strategies_config_hash
            and self.config == other.config
            and self.summary == other.summary
            and self.health == other.health
            and self.knowledge == other.knowledge
            and self.errors == other.errors
            and self.warnings == other.warnings
            and self._timeline_equal_ignoring_timing(other.timeline)
        )

    def _timeline_equal_ignoring_timing(self, other_timeline: ReplayTimeline) -> bool:
        if self.timeline.session_id != other_timeline.session_id:
            return False
        if self.timeline.instrument != other_timeline.instrument:
            return False
        if self.timeline.snapshots != other_timeline.snapshots:
            return False
        if _substantive_events(self.timeline.events) != _substantive_events(
            other_timeline.events
        ):
            return False
        if len(self.timeline.traces) != len(other_timeline.traces):
            return False
        for ta, tb in zip(self.timeline.traces, other_timeline.traces, strict=True):
            if ta.snapshot_id != tb.snapshot_id or ta.timestamp != tb.timestamp:
                return False
            if not ta.evaluation.equals_ignoring_timing(tb.evaluation):
                return False
        return True


# ---------------------------------------------------------------------------
# ComparisonSummary (§15) — ``ReplayComparison.summary()``'s return type
# ---------------------------------------------------------------------------


class ComparisonSummary(BaseModel):
    """Rollup of ``ReplayComparison``'s metrics — what ``.summary()``
    returns and every ``.export()`` format embeds.

    All "delta" fields are ``b - a``: ``a`` is the baseline/control run,
    ``b`` is the variant being evaluated against it. Time-anchored fields
    (``trend_detection_delay_seconds``) are ``None`` unless ``alignment ==
    "same_session"`` — comparing clock times across different session dates
    or instruments isn't meaningful.
    """

    model_config = ConfigDict(frozen=True)

    replay_id_a: str = Field(min_length=1)
    replay_id_b: str = Field(min_length=1)
    instrument_a: str = Field(min_length=1)
    instrument_b: str = Field(min_length=1)
    session_date_a: date | None = None
    session_date_b: date | None = None
    alignment: str

    trend_detection_delay_seconds: float | None = None
    regime_stability_delta: float = 0.0
    confidence_stats_delta: dict[str, float] = Field(default_factory=dict)
    quality_stats_delta: dict[str, float] = Field(default_factory=dict)
    strategy_ranking_delta: dict[str, float] = Field(default_factory=dict)
    transition_rate_delta: float = 0.0

    divergence_point_count: int = Field(default=0, ge=0)
    total_candles_compared: int = Field(default=0, ge=0)


# ---------------------------------------------------------------------------
# ReplayKnowledge (§16) — session-level distilled artifact
# ---------------------------------------------------------------------------


class ReplayKnowledge(BaseModel):
    """The Learning Engine's future input surface. Small, per-session."""

    model_config = ConfigDict(frozen=True)

    replay_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    instrument: str = Field(min_length=1)
    session_date: date

    # Regime narrative
    market_summary: str = ""
    dominant_regime: MarketRegime
    regime_shares: dict[MarketRegime, float] = Field(default_factory=dict)
    regime_changes: int = 0
    first_trend_detected: time | None = None
    trend_duration_minutes: int = 0

    # Confidence + quality dynamics
    confidence_peak: int = 0
    confidence_trough: int = 100
    largest_confidence_drop: int = 0
    largest_confidence_drop_at: time | None = None
    average_market_quality: int = 0

    # Structural events
    false_breakouts: int = 0
    exhaustion_signals: int = 0
    reversal_signals: int = 0
    news_event_candles: int = 0

    # Session characteristics
    volatility_profile: dict[Volatility, float] = Field(default_factory=dict)
    dominant_session_phase: SessionPhase
    trade_allowed_share: float = Field(default=0.0, ge=0.0, le=1.0)

    # ML labelling
    session_class: SessionClass

    @field_validator("regime_shares", "volatility_profile")
    @classmethod
    def _shares_in_unit_interval(cls, v: dict) -> dict:
        for key, share in v.items():
            if not (0.0 <= share <= 1.0):
                raise ValueError(f"share {key!r}={share} must lie in [0, 1]")
        return v


# ReplayResult forward-references ReplayKnowledge; resolve now that both exist.
ReplayResult.model_rebuild()

_LIFECYCLE_EVENT_KINDS = frozenset(
    {ReplayEventKind.PAUSED, ReplayEventKind.RESUMED, ReplayEventKind.STOPPED}
)


def _substantive_events(events: list[ReplayEvent]) -> list[ReplayEvent]:
    """Events minus pause/resume/stop lifecycle bookkeeping — see
    ``ReplayResult.equals_ignoring_timing``."""
    return [e for e in events if e.kind not in _LIFECYCLE_EVENT_KINDS]


__all__ = [
    # Enums
    "ReplayMode",
    "ReplayEventKind",
    "SessionClass",
    # Config + event
    "ReplayConfig",
    "ReplayEvent",
    # Trace
    "LayerTrace",
    "EvaluationTrace",
    "DecisionTrace",
    # Bookmarks
    "Bookmark",
    # Diffs
    "FieldChange",
    "FeatureChange",
    "LayerContributionChange",
    "SnapshotDiff",
    # Reports
    "ReplaySummary",
    "ReplayHealthReport",
    "StageBenchmark",
    "ReplayBenchmarks",
    # Manifest + result
    "ReplayManifest",
    "ReplayTimeline",
    "ReplayResult",
    "ReplayKnowledge",
    # Comparison
    "ComparisonSummary",
]
