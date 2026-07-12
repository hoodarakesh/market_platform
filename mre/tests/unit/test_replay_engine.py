"""M4 acceptance: ``ReplayEngine`` — SINGLE_CANDLE matches a direct
``evaluate_traced()`` call, benchmarks populate, and the manifest hash is
stable across two engines built from identical inputs."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from mre.contracts import ReplayConfig
from mre.engine import ReplayEngine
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


@pytest.fixture
def replay_config_local(nifty_profile) -> ReplayConfig:
    return ReplayConfig(
        replay_id="replay-m4",
        session_id="m4-session",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=datetime(2026, 1, 8, tzinfo=IST).date(),
    )


@pytest.fixture
def engine(replay_config_local, repo, builder, mie_engine, fixture_db_path) -> ReplayEngine:
    return ReplayEngine(
        config=replay_config_local,
        repository=repo,
        feature_builder=builder,
        mie_engine=mie_engine,
        database_path=fixture_db_path,
    )


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------


def test_manifest_built_at_construction(engine, replay_config_local) -> None:
    assert engine.manifest.replay_id == replay_config_local.replay_id
    assert engine.manifest.config_hash
    assert engine.manifest.database_hash
    assert engine.manifest.mie_version


def test_manifest_hash_stable_across_two_engines_same_inputs(
    replay_config_local, repo, builder, mie_engine, fixture_db_path
) -> None:
    engine_a = ReplayEngine(
        config=replay_config_local,
        repository=repo,
        feature_builder=builder,
        mie_engine=mie_engine,
        database_path=fixture_db_path,
    )
    engine_b = ReplayEngine(
        config=replay_config_local,
        repository=repo,
        feature_builder=builder,
        mie_engine=mie_engine,
        database_path=fixture_db_path,
    )
    assert engine_a.manifest.config_hash == engine_b.manifest.config_hash
    assert engine_a.manifest.database_hash == engine_b.manifest.database_hash


def test_manifest_hash_moves_with_config(
    repo, builder, mie_engine, fixture_db_path, nifty_profile
) -> None:
    cfg_a = ReplayConfig(
        replay_id="a",
        session_id="s",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=datetime(2026, 1, 8, tzinfo=IST).date(),
    )
    cfg_b = cfg_a.model_copy(update={"trace_enabled": False})
    engine_a = ReplayEngine(cfg_a, repo, builder, mie_engine, fixture_db_path)
    engine_b = ReplayEngine(cfg_b, repo, builder, mie_engine, fixture_db_path)
    assert engine_a.manifest.config_hash != engine_b.manifest.config_hash


# ---------------------------------------------------------------------------
# SINGLE_CANDLE
# ---------------------------------------------------------------------------


def test_run_single_candle_matches_direct_evaluate_traced(
    engine, repo, builder, mie_engine, nifty_profile, replay_config_local
) -> None:
    from mie.contracts import MarketInputs

    from mre.engine.pipeline import deterministic_id

    as_of = datetime(2026, 1, 8, 11, 0, tzinfo=IST)

    direct_store = builder.build(NIFTY, as_of, repo)
    direct_inputs = MarketInputs(
        snapshot_id=deterministic_id(NIFTY, as_of),
        sequence=0,
        # Must match `engine`'s own config.session_id — MarketInputs.session_id
        # flows straight into the snapshot, so a mismatch here would make this
        # an unfair (and wrong) comparison, not a real equivalence check.
        session_id=replay_config_local.session_id,
        timestamp=as_of,
        asset=nifty_profile,
        store=direct_store,
        previous_snapshot=None,
    )
    direct_snapshot, _ = mie_engine.evaluate_traced(direct_inputs)

    engine_snapshot, engine_trace = engine.run_single_candle(as_of)

    assert engine_snapshot.model_dump_json() == direct_snapshot.model_dump_json()
    assert engine_trace is not None


def test_run_single_candle_appends_to_timeline(engine) -> None:
    as_of = datetime(2026, 1, 8, 11, 0, tzinfo=IST)
    engine.run_single_candle(as_of)
    assert len(engine.timeline.snapshots) == 1
    assert len(engine.timeline.traces) == 1
    assert engine.timeline.snapshots[0].timestamp == as_of


# ---------------------------------------------------------------------------
# STEP
# ---------------------------------------------------------------------------


def test_step_starts_at_configured_start_time(replay_config_local, repo, builder, mie_engine, fixture_db_path) -> None:
    cfg = replay_config_local.model_copy(update={"start_time": None})
    engine = ReplayEngine(cfg, repo, builder, mie_engine, fixture_db_path)
    snapshot, _ = engine.step()
    expected_start = datetime.combine(
        cfg.session_date, cfg.asset_profile.session_open, tzinfo=IST
    )
    assert snapshot.timestamp == expected_start


def test_step_advances_by_one_minute_each_call(engine) -> None:
    snap1, _ = engine.step()
    snap2, _ = engine.step()
    assert snap2.timestamp == snap1.timestamp + timedelta(minutes=1)
    assert len(engine.timeline.snapshots) == 2


def test_step_sequence_increments(engine) -> None:
    engine.step()
    engine.step()
    engine.step()
    assert engine.context.sequence == 3


# ---------------------------------------------------------------------------
# Benchmarks
# ---------------------------------------------------------------------------


def test_benchmarks_populated_after_single_candle(engine) -> None:
    engine.run_single_candle(datetime(2026, 1, 8, 11, 0, tzinfo=IST))
    stage_names = {s.stage for s in engine.context.running_benchmarks.stages}
    assert "feature_build" in stage_names
    assert "mie_evaluate" in stage_names
    for s in engine.context.running_benchmarks.stages:
        assert s.calls >= 1


def test_benchmarks_accumulate_across_steps(engine) -> None:
    engine.step()
    engine.step()
    feature_build = next(
        s for s in engine.context.running_benchmarks.stages if s.stage == "feature_build"
    )
    assert feature_build.calls == 2
