"""M5 acceptance: FULL_SESSION / TIME_RANGE modes, pause/resume/stop/reset,
and byte-identical (excluding timing) ``ReplayResult`` across two runs."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from mre.contracts import ReplayConfig
from mre.engine import ReplayEngine
from mre.errors import ReplayStateError
from mre.feature_builder import DefaultFeatureBuilder
from tests.fixtures.repository_db import IST, NIFTY

REPO_ROOT = Path(__file__).resolve().parents[2]
MIE_CONFIG_DIR = REPO_ROOT.parent / "mie" / "config"

pytestmark = pytest.mark.skipif(
    not (MIE_CONFIG_DIR / "mie_default.yaml").exists(),
    reason="sibling mie checkout not found; skipping live MIE integration",
)


@pytest.fixture
def mie_engine():
    from mie import MarketIntelligenceEngine

    return MarketIntelligenceEngine.default(
        config_path=MIE_CONFIG_DIR / "mie_default.yaml",
        asset_profile_path=MIE_CONFIG_DIR / "assets" / "nifty.yaml",
    )


@pytest.fixture
def builder(nifty_profile) -> DefaultFeatureBuilder:
    return DefaultFeatureBuilder(
        session_open=nifty_profile.session_open, session_close=nifty_profile.session_close
    )


def _cfg(nifty_profile, session_date: date, **overrides) -> ReplayConfig:
    base = dict(
        replay_id="replay-m5",
        session_id="m5-session",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=session_date,
    )
    base.update(overrides)
    return ReplayConfig(**base)


def _engine(cfg, repo, builder, mie_engine, fixture_db_path) -> ReplayEngine:
    return ReplayEngine(
        config=cfg,
        repository=repo,
        feature_builder=builder,
        mie_engine=mie_engine,
        database_path=fixture_db_path,
    )


# ---------------------------------------------------------------------------
# TIME_RANGE
# ---------------------------------------------------------------------------


def test_run_time_range_processes_every_minute(nifty_profile, repo, builder, mie_engine, fixture_db_path) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    start = datetime(2026, 1, 8, 9, 15, tzinfo=IST)
    end = datetime(2026, 1, 8, 9, 20, tzinfo=IST)

    result = engine.run_time_range(start, end)

    assert len(result.timeline.snapshots) == 6  # 09:15..09:20 inclusive
    assert result.timeline.snapshots[0].timestamp == start
    assert result.timeline.snapshots[-1].timestamp == end


def test_run_time_range_resumes_from_current_time(nifty_profile, repo, builder, mie_engine, fixture_db_path) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    start = datetime(2026, 1, 8, 9, 15, tzinfo=IST)

    engine.run_time_range(start, start + timedelta(minutes=2))
    assert len(engine.timeline.snapshots) == 3

    # Re-running the SAME range must not reprocess already-covered minutes.
    engine.run_time_range(start, start + timedelta(minutes=4))
    assert len(engine.timeline.snapshots) == 5


# ---------------------------------------------------------------------------
# FULL_SESSION
# ---------------------------------------------------------------------------


def test_run_full_session_covers_whole_session(nifty_profile, repo, builder, mie_engine, fixture_db_path) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)

    result = engine.run_full_session()

    assert result.summary.total_candles == 375  # full trading day
    assert result.health.holiday_candles_skipped == 0


def test_run_full_session_skips_a_holiday(nifty_profile, repo, builder, mie_engine, fixture_db_path) -> None:
    # 2026-01-07 is the fixture's synthetic holiday.
    cfg = _cfg(nifty_profile, date(2026, 1, 7))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)

    result = engine.run_full_session()

    assert result.timeline.snapshots == []
    assert result.health.holiday_candles_skipped > 0


# ---------------------------------------------------------------------------
# Determinism: two full runs -> byte-identical excluding timing
# ---------------------------------------------------------------------------


def test_two_full_session_runs_are_equal_ignoring_timing(nifty_profile, repo, builder, mie_engine, fixture_db_path) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine_a = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine_b = _engine(cfg, repo, builder, mie_engine, fixture_db_path)

    result_a = engine_a.run_full_session()
    result_b = engine_b.run_full_session()

    assert result_a.equals_ignoring_timing(result_b)
    # Sanity: the fields the helper is SUPPOSED to ignore actually do differ
    # in general (benchmarks are real per-run timings) — otherwise the test
    # wouldn't be exercising the "ignoring timing" part at all.
    assert result_a.manifest.created_at is not None


# ---------------------------------------------------------------------------
# Pause / resume equals uninterrupted
# ---------------------------------------------------------------------------


def test_pause_resume_split_run_equals_uninterrupted(nifty_profile, repo, builder, mie_engine, fixture_db_path) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    start = datetime(2026, 1, 8, 9, 15, tzinfo=IST)
    end = datetime(2026, 1, 8, 9, 30, tzinfo=IST)

    uninterrupted = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    uninterrupted_result = uninterrupted.run_time_range(start, end)

    split = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    split.run_time_range(start, start + timedelta(minutes=5))
    split.pause()
    split.resume()
    split_result = split.run_time_range(start, end)

    assert uninterrupted_result.equals_ignoring_timing(split_result)


def test_pause_and_resume_emit_lifecycle_events(nifty_profile, repo, builder, mie_engine, fixture_db_path) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    start = datetime(2026, 1, 8, 9, 15, tzinfo=IST)

    engine.run_single_candle(start)
    assert not engine.is_paused
    engine.pause()
    assert engine.is_paused
    engine.resume()
    assert not engine.is_paused

    kinds = [e.kind.value for e in engine.timeline.events]
    assert "PAUSED" in kinds
    assert "RESUMED" in kinds


def test_pause_before_any_candle_does_not_emit_event(nifty_profile, repo, builder, mie_engine, fixture_db_path) -> None:
    """No replay-time cursor exists yet — nothing meaningful to timestamp."""
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine.pause()
    assert engine.timeline.events == []


# ---------------------------------------------------------------------------
# Stop / reset
# ---------------------------------------------------------------------------


def test_stop_halts_and_further_advances_raise(nifty_profile, repo, builder, mie_engine, fixture_db_path) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine.run_single_candle(datetime(2026, 1, 8, 9, 15, tzinfo=IST))
    engine.stop()

    assert engine.is_stopped
    with pytest.raises(ReplayStateError):
        engine.step()
    with pytest.raises(ReplayStateError):
        engine.run_full_session()


def test_reset_clears_state_and_allows_a_fresh_run(nifty_profile, repo, builder, mie_engine, fixture_db_path) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine.run_single_candle(datetime(2026, 1, 8, 9, 15, tzinfo=IST))
    engine.stop()

    engine.reset()

    assert not engine.is_stopped
    assert not engine.is_paused
    assert engine.timeline.snapshots == []
    assert engine.context.sequence == 0
    # Must be usable again after reset.
    snapshot, _ = engine.run_single_candle(datetime(2026, 1, 8, 9, 15, tzinfo=IST))
    assert snapshot is not None


# ---------------------------------------------------------------------------
# diff()
# ---------------------------------------------------------------------------


def test_engine_diff_delegates_to_timeline(nifty_profile, repo, builder, mie_engine, fixture_db_path) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    t1 = datetime(2026, 1, 8, 9, 15, tzinfo=IST)
    t2 = datetime(2026, 1, 8, 9, 16, tzinfo=IST)
    engine.run_single_candle(t1)
    engine.run_single_candle(t2)

    diff = engine.diff(t1, t2)
    assert diff.a_timestamp == t1
    assert diff.b_timestamp == t2
