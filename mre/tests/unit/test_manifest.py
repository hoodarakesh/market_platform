"""M0 acceptance: manifest hash is stable across runs; config/db mutations move the hash."""

from __future__ import annotations

from pathlib import Path

import pytest

from mre import ReplayClock, build_manifest


@pytest.fixture
def fake_db(tmp_path: Path) -> Path:
    db = tmp_path / "fake.db"
    db.write_bytes(b"sqlite3-fake-payload" * 128)
    return db


@pytest.fixture
def clock() -> ReplayClock:
    return ReplayClock()


def test_manifest_hash_stable_for_same_inputs(replay_config, fake_db, clock) -> None:
    m1 = build_manifest(config=replay_config, database_path=fake_db, clock=clock)
    m2 = build_manifest(config=replay_config, database_path=fake_db, clock=clock)
    # created_at is real-time and will differ, but the deterministic hashes must not.
    assert m1.config_hash == m2.config_hash
    assert m1.database_hash == m2.database_hash


def test_config_change_moves_config_hash(replay_config, fake_db, clock) -> None:
    m1 = build_manifest(config=replay_config, database_path=fake_db, clock=clock)
    tweaked = replay_config.model_copy(update={"replay_id": "replay-2"})
    m2 = build_manifest(config=tweaked, database_path=fake_db, clock=clock)
    assert m1.config_hash != m2.config_hash


def test_db_change_moves_db_hash(replay_config, fake_db, clock, tmp_path: Path) -> None:
    m1 = build_manifest(config=replay_config, database_path=fake_db, clock=clock)
    fake_db.write_bytes(b"different-bytes")
    m2 = build_manifest(config=replay_config, database_path=fake_db, clock=clock)
    assert m1.database_hash != m2.database_hash


def test_strategies_hash_optional(replay_config, fake_db, clock, tmp_path: Path) -> None:
    strat = tmp_path / "strategies.yaml"
    strat.write_text("strategies: {}\n")
    m = build_manifest(
        config=replay_config,
        database_path=fake_db,
        clock=clock,
        strategies_config_path=strat,
    )
    assert m.strategies_config_hash is not None
    assert len(m.strategies_config_hash) == 64


def test_versions_and_platform_populated(replay_config, fake_db, clock) -> None:
    m = build_manifest(config=replay_config, database_path=fake_db, clock=clock)
    assert m.engine_version
    assert m.mie_version
    assert m.feature_builder_version
    assert m.python_version.count(".") >= 2
    assert m.platform
