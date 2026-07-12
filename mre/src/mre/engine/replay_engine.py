"""``ReplayEngine`` — §10.

M4 established SINGLE_CANDLE / STEP on top of ``process_candle``. M5 adds:

- FULL_SESSION / TIME_RANGE drivers (loop over ``step()``-style advances,
  with per-candle health probing folded in).
- pause() / resume() / stop() / reset() lifecycle, backed by
  ``ReplayClock.replay_now()`` for event timestamps — never the wall clock.
- ``build_result()`` assembling the full ``ReplayResult`` (§9.4): manifest +
  config + summary + health + benchmarks + timeline.
- ``diff(a, b)`` — thin wrapper over ``ReplayTimeline.diff()`` using this
  engine's own config thresholds.

M6 adds:

- ``seek(t)`` / ``TimeTravelState`` — jump the replay's view to any
  timestamp, computing forward only through candles not already processed.
- ``bookmark()`` / ``bookmarks()`` / ``goto_bookmark()`` — named points in
  replay time, backed by ``BookmarkStore`` (optionally persisted to
  ``config.bookmarks_path``).
- Optional per-candle store history (when ``config.store_stores``), so
  time-travel can inspect the exact store used for any past candle, not
  just the most recent one.

M7-M8 (continuous mode + exporters + knowledge, comparison) build further
on this same core.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from mie.errors import MIEInputError

from ..clock import ReplayClock
from ..context import ReplayContext
from ..contracts import (
    Bookmark,
    DecisionTrace,
    ReplayBenchmarks,
    ReplayConfig,
    ReplayEvent,
    ReplayEventKind,
    ReplayManifest,
    ReplayResult,
    ReplayTimeline,
    SnapshotDiff,
)
from ..errors import FrozenNamespaceViolationError, PointInTimeViolationError, ReplayStateError
from ..manifest import build_manifest
from ..report.health import build_health_report
from ..report.summary import build_summary
from ..repository.protocol import Timeframe
from . import benchmarks
from .bookmarks import BookmarkStore
from .pipeline import process_candle
from .state import TimeTravelState

if TYPE_CHECKING:
    from mie import MarketIntelligenceEngine
    from mie.contracts import MarketRegime, MarketSnapshot
    from mie.feature_store import MarketFeatureStore

    from ..feature_builder.protocol import CandleSource, FeatureBuilder
    from ..repository.protocol import Candle
    from ..strategy.protocol import StrategyPlugin

_COUNTERS_KEY = "_health_counters"
_MISSING_FEATURES_KEY = "_missing_features"

# A small canonical set of MIE-relevant keys — used only for the
# ``missing_features`` health signal, and only when ``config.store_stores``
# keeps the built store around to inspect.
_EXPECTED_FEATURE_KEYS = (
    "daily.close",
    "hourly.close",
    "hourly.adx",
    "hourly.adx_slope",
    "hourly.atr",
    "hourly.rsi",
    "hourly.ema9",
    "hourly.ema20",
    "hourly.ema50",
    "tf15.close",
    "tf15.vwap",
    "tf15.vwap_cross_count",
    "tf5.close",
    "tf5.range_pct",
    "tf5.range_pct_avg",
)

# Violation exception types that stop a replay and increment a health
# counter. MIEInputError is included defensively (raised if raw namespaces
# somehow reach evaluate() unfrozen — structurally shouldn't happen given
# the Feature Builder's own contract, but a leaky fake builder in a test
# double is exactly what this exists to catch).
_FROZEN_NAMESPACE_ERRORS = (FrozenNamespaceViolationError, MIEInputError)


class ReplayEngine:
    """Drives ``process_candle`` for one replay run.

    ``database_path`` is required explicitly (rather than introspected from
    ``repository``) so the engine stays decoupled from any concrete
    repository implementation — it only needs something satisfying the
    ``CandleSource`` shape.
    """

    def __init__(
        self,
        config: ReplayConfig,
        repository: CandleSource,
        feature_builder: FeatureBuilder,
        mie_engine: MarketIntelligenceEngine,
        database_path: str | Path,
        strategy: StrategyPlugin | None = None,
        strategies_config_path: str | Path | None = None,
        clock: ReplayClock | None = None,
    ) -> None:
        self._config = config
        self._repository = repository
        self._feature_builder = feature_builder
        self._mie_engine = mie_engine
        self._strategy = strategy
        self._clock = clock or ReplayClock()
        self._paused = False
        self._stopped = False
        self._stores_by_time: dict[datetime, MarketFeatureStore] = {}
        self._bookmark_store = BookmarkStore(path=config.bookmarks_path)
        self._wall_start_ns = self._clock.monotonic_ns()

        self.manifest: ReplayManifest = build_manifest(
            config=config,
            database_path=Path(database_path),
            clock=self._clock,
            strategies_config_path=(
                Path(strategies_config_path) if strategies_config_path else None
            ),
        )
        self.context = ReplayContext(
            replay_id=config.replay_id,
            session_id=config.session_id,
            instrument=config.instrument,
        )
        self.timeline = ReplayTimeline(
            session_id=config.session_id, instrument=config.instrument
        )

    # ------------------------------------------------------------------
    # SINGLE_CANDLE
    # ------------------------------------------------------------------

    def run_single_candle(self, t: datetime) -> tuple[MarketSnapshot, DecisionTrace | None]:
        """Process exactly the candle at ``t``.

        Yields a snapshot identical to calling
        ``feature_builder.build(...)`` + ``mie_engine.evaluate_traced(...)``
        directly with the same ``(instrument, as_of, previous_snapshot)`` —
        this method is a thin, side-effect-recording wrapper around that
        same call, nothing more.
        """
        return self._advance(t)

    # ------------------------------------------------------------------
    # STEP
    # ------------------------------------------------------------------

    def step(self) -> tuple[MarketSnapshot, DecisionTrace | None]:
        """Process the next 1-minute candle after ``context.current_time``.

        The first call (``context.current_time is None``) starts at
        ``config.start_time`` (or the asset's session open if unset).
        """
        return self._advance(self._next_timestamp())

    def _next_timestamp(self) -> datetime:
        if self.context.current_time is None:
            start_time = self._config.start_time or self._config.asset_profile.session_open
            return datetime.combine(
                self._config.session_date, start_time, tzinfo=self._tzinfo()
            )
        return self.context.current_time + timedelta(minutes=1)

    def _tzinfo(self):
        from zoneinfo import ZoneInfo

        return ZoneInfo(self._config.asset_profile.timezone)

    # ------------------------------------------------------------------
    # TIME_RANGE / FULL_SESSION
    # ------------------------------------------------------------------

    def run_time_range(self, start: datetime, end: datetime) -> ReplayResult:
        """Process every 1-minute candle in ``[start, end]``, health-probed.

        Resumes from ``context.current_time + 1min`` if this engine has
        already processed part of the range (e.g. after a pause/resume
        split) rather than reprocessing from ``start`` again.
        """
        if self._stopped:
            raise ReplayStateError("cannot run a stopped ReplayEngine; call reset() first")

        resume_point = self.context.current_time
        t = start if resume_point is None else max(start, resume_point + timedelta(minutes=1))

        while t <= end:
            self._probe_and_advance(t)
            if self._stopped:
                break
            t = self.context.current_time + timedelta(minutes=1)

        return self.build_result()

    def run_full_session(self) -> ReplayResult:
        """Process the whole configured session date, or skip it if it's a holiday."""
        if self._stopped:
            raise ReplayStateError("cannot run a stopped ReplayEngine; call reset() first")

        start, end = self._session_bounds()

        if self._repository.is_holiday(self._config.instrument, self._config.session_date):
            expected_bars = int((end - start).total_seconds() // 60) + 1
            _bump_counter(self.context, "holiday_candles_skipped", by=expected_bars)
            return self.build_result()

        return self.run_time_range(start, end)

    def _session_bounds(self) -> tuple[datetime, datetime]:
        """The configured session's ``[start, end]`` as tz-aware datetimes.

        ``end_time`` denotes the session's *close boundary*, not a tradeable
        minute (the DB interface's own convention: a full day runs 09:15
        through 15:29 inclusive when close is 15:30). Step back one minute
        so the inclusive ``[start, end]`` range matches actual candles.
        """
        start_time = self._config.start_time or self._config.asset_profile.session_open
        end_time = self._config.end_time or self._config.asset_profile.session_close
        start = datetime.combine(self._config.session_date, start_time, tzinfo=self._tzinfo())
        end = datetime.combine(
            self._config.session_date, end_time, tzinfo=self._tzinfo()
        ) - timedelta(minutes=1)
        return start, end

    def _probe_and_advance(self, t: datetime) -> None:
        candle = self._repository.get_candle_at(self._config.instrument, Timeframe.MINUTE_1, t)
        if candle is None:
            _bump_counter(self.context, "missing_candle")
        else:
            for issue in _validate_candle(candle):
                _bump_counter(self.context, "bad_row")
                self.context.warnings.append(f"bad_row: {t.isoformat()} {issue}")

        try:
            self._advance(t)
        except PointInTimeViolationError as e:
            _bump_counter(self.context, "point_in_time_violation")
            self.context.errors.append(f"point_in_time_violation: {e}")
            self._stopped = True
            return
        except _FROZEN_NAMESPACE_ERRORS as e:
            _bump_counter(self.context, "frozen_namespace_violation")
            self.context.errors.append(f"frozen_namespace_violation: {e}")
            self._stopped = True
            return

        if self._config.store_stores and self.context.previous_store is not None:
            missing = self.context.metadata.setdefault(_MISSING_FEATURES_KEY, {})
            for key in _EXPECTED_FEATURE_KEYS:
                if not self.context.previous_store.exists(key):
                    missing[key] = missing.get(key, 0) + 1

    # ------------------------------------------------------------------
    # Lifecycle: pause / resume / stop / reset
    # ------------------------------------------------------------------

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def is_stopped(self) -> bool:
        return self._stopped

    def pause(self) -> None:
        self._paused = True
        self._emit_lifecycle_event(ReplayEventKind.PAUSED)

    def resume(self) -> None:
        self._paused = False
        self._emit_lifecycle_event(ReplayEventKind.RESUMED)

    def stop(self) -> None:
        self._stopped = True
        self._emit_lifecycle_event(ReplayEventKind.STOPPED)

    def reset(self) -> None:
        """Return to a fresh, unprocessed state. Manifest is untouched —
        it describes the (config, DB) pairing, not run progress. Bookmarks
        survive reset(): they're independent of run progress and may have
        been loaded from ``config.bookmarks_path`` for exactly this purpose
        (continued debugging across runs)."""
        self.context = ReplayContext(
            replay_id=self._config.replay_id,
            session_id=self._config.session_id,
            instrument=self._config.instrument,
        )
        self.timeline = ReplayTimeline(
            session_id=self._config.session_id, instrument=self._config.instrument
        )
        self._stores_by_time = {}
        self._clock.reset()
        self._wall_start_ns = self._clock.monotonic_ns()
        self._paused = False
        self._stopped = False

    def _emit_lifecycle_event(self, kind: ReplayEventKind) -> None:
        replay_now = self._clock.replay_now()
        if replay_now is None:
            return  # nothing meaningful to timestamp the event with yet
        self.timeline.events.append(
            ReplayEvent(kind=kind, timestamp=replay_now, sequence=self.context.sequence)
        )

    # ------------------------------------------------------------------
    # Shared advance + timeline bookkeeping
    # ------------------------------------------------------------------

    def _advance(self, t: datetime) -> tuple[MarketSnapshot, DecisionTrace | None]:
        if self._stopped:
            raise ReplayStateError("cannot advance a stopped ReplayEngine; call reset() first")

        previous_regime: MarketRegime | None = (
            self.context.previous_snapshot.market_regime
            if self.context.previous_snapshot
            else None
        )

        snapshot, trace = process_candle(
            t,
            self._config,
            self.context,
            self._repository,
            self._feature_builder,
            self._mie_engine,
            self._strategy,
        )

        self._append_to_timeline(snapshot, trace, previous_regime)
        if self._config.store_stores and self.context.previous_store is not None:
            self._stores_by_time[t] = self.context.previous_store
        self._clock.advance_to(t)
        return snapshot, trace

    def _append_to_timeline(
        self,
        snapshot: MarketSnapshot,
        trace: DecisionTrace | None,
        previous_regime: MarketRegime | None,
    ) -> None:
        self.timeline.snapshots.append(snapshot)
        if self._config.trace_enabled:
            if trace is None:  # pragma: no cover - process_candle's own invariant
                raise RuntimeError("trace_enabled=True but process_candle returned no trace")
            self.timeline.traces.append(trace)

        if previous_regime is not None and snapshot.market_regime != previous_regime:
            self.timeline.events.append(
                ReplayEvent(
                    kind=ReplayEventKind.REGIME_CHANGE,
                    timestamp=snapshot.timestamp,
                    sequence=snapshot.sequence,
                    payload={
                        "from": previous_regime.value,
                        "to": snapshot.market_regime.value,
                    },
                )
            )

    # ------------------------------------------------------------------
    # Time travel + bookmarks (§11)
    # ------------------------------------------------------------------

    def seek(self, t: datetime) -> TimeTravelState:
        """Jump the replay's view to timestamp ``t``.

        An already-processed ``t`` is a pure lookup — no recomputation, and
        ``context.current_time`` (the forward-progress high-water mark) is
        left untouched so a later ``step()``/``run_time_range()`` continues
        from there, not from ``t``. An unreached ``t`` is fast-forwarded to
        via ``run_time_range()`` from the session start; its own resume
        logic means any already-processed prefix is not redone. Both paths
        run the identical deterministic pipeline over the identical candles
        in the identical order, which is exactly why seeking from a fresh
        engine equals seeking after an arbitrary sequence of steps.
        """
        existing = self.timeline.snapshot_at(t)
        if existing is None:
            if self._stopped:
                raise ReplayStateError("cannot seek a stopped ReplayEngine; call reset() first")
            session_start, _ = self._session_bounds()
            self.run_time_range(session_start, t)
            existing = self.timeline.snapshot_at(t)
            if existing is None:
                raise ValueError(
                    f"seek target {t.isoformat()} was not reached "
                    "(holiday, out of session range, or not minute-aligned)"
                )

        return TimeTravelState(
            current_time=t,
            sequence=existing.sequence,
            snapshot=existing,
            store=self._stores_by_time.get(t),
            decision_trace=self.timeline.trace_at(t),
            bookmark=self._bookmark_store.at(t),
        )

    def bookmark(self, label: str, note: str = "", tags: list[str] | None = None) -> Bookmark:
        """Name the most recently processed candle. A pure annotation — it
        never touches the timeline, so replay output is unaffected by
        whatever bookmarks were placed (or not) during a run."""
        snapshot = self.context.previous_snapshot
        if snapshot is None:
            raise ReplayStateError("cannot bookmark before any candle has been processed")
        bm = Bookmark(
            label=label,
            timestamp=snapshot.timestamp,
            sequence=snapshot.sequence,
            note=note,
            tags=list(tags) if tags else [],
        )
        self._bookmark_store.add(bm)
        return bm

    def bookmarks(self) -> list[Bookmark]:
        return self._bookmark_store.all()

    def goto_bookmark(self, label: str) -> TimeTravelState:
        """Sugar for ``seek(bookmark.timestamp)``."""
        bm = self._bookmark_store.get(label)
        return self.seek(bm.timestamp)

    def store_at(self, t: datetime) -> MarketFeatureStore | None:
        """The feature store used for candle ``t``, if ``store_stores`` was
        enabled when it was processed."""
        return self._stores_by_time.get(t)

    # ------------------------------------------------------------------
    # Result assembly + diffing
    # ------------------------------------------------------------------

    def build_result(self) -> ReplayResult:
        return ReplayResult(
            manifest=self.manifest,
            config=self._config,
            summary=build_summary(self.timeline),
            health=build_health_report(self.context, self.timeline),
            benchmarks=self._finalize_benchmarks(),
            knowledge=None,
            timeline=self.timeline,
            output_paths={},
            errors=list(self.context.errors),
            warnings=list(self.context.warnings),
        )

    def _finalize_benchmarks(self) -> ReplayBenchmarks:
        """Fill in the whole-run fields ``benchmarks.stage()`` doesn't (and
        can't) touch — wall duration since this engine was constructed (or
        last ``reset()``), peak RSS, and throughput. Per-stage timings are
        already populated incrementally in ``ctx.running_benchmarks.stages``.
        """
        wall_duration_ms = (self._clock.monotonic_ns() - self._wall_start_ns) // 1_000_000
        candle_count = len(self.timeline.snapshots)
        snapshots_per_second = (
            candle_count / (wall_duration_ms / 1000.0) if wall_duration_ms > 0 else 0.0
        )
        return self.context.running_benchmarks.model_copy(
            update={
                "wall_duration_ms": wall_duration_ms,
                "peak_rss_mb": benchmarks.peak_rss_mb(),
                "snapshots_per_second": snapshots_per_second,
            }
        )

    def diff(self, a: datetime, b: datetime) -> SnapshotDiff:
        """§10 — diff two processed candles using this engine's own
        material-change thresholds."""
        return self.timeline.diff(
            a,
            b,
            material_change_relative_pct=self._config.material_change_relative_pct,
            material_change_absolute=self._config.material_change_absolute,
        )


def _bump_counter(ctx: ReplayContext, key: str, *, by: int = 1) -> None:
    counters: dict[str, int] = ctx.metadata.setdefault(_COUNTERS_KEY, {})
    counters[key] = counters.get(key, 0) + by


def _validate_candle(candle: Candle) -> list[str]:
    """Structural sanity checks a ``Candle`` model doesn't already enforce.

    ``volume < 0`` is deliberately not checked here — ``Candle.volume``
    has ``ge=0`` at the model level, so that state cannot exist.
    """
    issues: list[str] = []
    if candle.high < candle.low:
        issues.append("high < low")
    for field_name, value in (
        ("open", candle.open),
        ("high", candle.high),
        ("low", candle.low),
        ("close", candle.close),
    ):
        if math.isnan(value):
            issues.append(f"NaN {field_name}")
    return issues


__all__ = ["ReplayEngine"]
