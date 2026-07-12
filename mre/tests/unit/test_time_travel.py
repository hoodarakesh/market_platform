"""M6 acceptance: ``seek()`` / ``TimeTravelState``, bookmarks, and optional
per-candle store persistence (§11)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from mre.contracts import ReplayConfig
from mre.engine import ReplayEngine
from mre.errors import BookmarkError, ReplayStateError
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
        replay_id="replay-m6",
        session_id="m6-session",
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
# seek()
# ---------------------------------------------------------------------------


def test_seek_from_fresh_engine_equals_seek_after_arbitrary_steps(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    target = datetime(2026, 1, 8, 9, 20, tzinfo=IST)

    fresh = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    fresh_state = fresh.seek(target)

    stepped = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    for _ in range(6):  # 09:15..09:20 inclusive
        stepped.step()
    stepped_state = stepped.seek(target)  # already processed -> pure lookup

    assert fresh_state.current_time == stepped_state.current_time == target
    assert fresh_state.sequence == stepped_state.sequence
    assert fresh_state.snapshot == stepped_state.snapshot


def test_seek_fast_forwards_from_partial_progress(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    start = datetime(2026, 1, 8, 9, 15, tzinfo=IST)
    partial_end = datetime(2026, 1, 8, 9, 17, tzinfo=IST)
    target = datetime(2026, 1, 8, 9, 25, tzinfo=IST)

    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine.run_time_range(start, partial_end)
    assert len(engine.timeline.snapshots) == 3

    state = engine.seek(target)

    assert state.current_time == target
    assert state.snapshot is not None
    assert state.snapshot.timestamp == target
    assert len(engine.timeline.snapshots) == 11  # 09:15..09:25 inclusive


def test_seek_backward_is_lookup_and_preserves_forward_progress(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    start = datetime(2026, 1, 8, 9, 15, tzinfo=IST)
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine.run_time_range(start, start + timedelta(minutes=5))
    furthest = engine.context.current_time
    n_before = len(engine.timeline.snapshots)

    rewound = engine.seek(start)

    assert rewound.current_time == start
    assert engine.context.current_time == furthest
    assert len(engine.timeline.snapshots) == n_before

    engine.step()
    assert engine.context.current_time == furthest + timedelta(minutes=1)
    assert len(engine.timeline.snapshots) == n_before + 1


def test_seek_to_already_processed_works_even_when_stopped(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    t = datetime(2026, 1, 8, 9, 15, tzinfo=IST)
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine.run_single_candle(t)
    engine.stop()

    state = engine.seek(t)
    assert state.snapshot is not None
    assert state.snapshot.timestamp == t


def test_seek_unreached_target_raises_on_stopped_engine(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine.run_single_candle(datetime(2026, 1, 8, 9, 15, tzinfo=IST))
    engine.stop()

    with pytest.raises(ReplayStateError):
        engine.seek(datetime(2026, 1, 8, 9, 30, tzinfo=IST))


# ---------------------------------------------------------------------------
# Bookmarks
# ---------------------------------------------------------------------------


def test_bookmark_before_any_candle_raises(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    with pytest.raises(ReplayStateError):
        engine.bookmark("too-early")


def test_bookmark_records_current_candle_and_lists(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    t = datetime(2026, 1, 8, 9, 16, tzinfo=IST)
    engine.run_single_candle(datetime(2026, 1, 8, 9, 15, tzinfo=IST))
    engine.run_single_candle(t)

    bm = engine.bookmark("interesting", note="volume spike")

    assert bm.timestamp == t
    assert bm.label == "interesting"
    assert engine.bookmarks() == [bm]


def test_bookmark_label_collision_raises(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine.run_single_candle(datetime(2026, 1, 8, 9, 15, tzinfo=IST))
    engine.bookmark("dup")

    with pytest.raises(BookmarkError):
        engine.bookmark("dup")


def test_goto_bookmark_seeks_to_bookmarked_time(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    start = datetime(2026, 1, 8, 9, 15, tzinfo=IST)
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine.run_time_range(start, start + timedelta(minutes=5))
    bm = engine.bookmark("mid")

    state = engine.goto_bookmark("mid")

    assert state.current_time == bm.timestamp
    assert state.bookmark == bm


def test_goto_unknown_bookmark_raises(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    with pytest.raises(BookmarkError):
        engine.goto_bookmark("nope")


def test_bookmarks_persist_and_reload(
    nifty_profile, repo, builder, mie_engine, fixture_db_path, tmp_path
) -> None:
    bookmarks_path = tmp_path / "bookmarks.json"
    cfg = _cfg(nifty_profile, date(2026, 1, 8), bookmarks_path=bookmarks_path)
    start = datetime(2026, 1, 8, 9, 15, tzinfo=IST)

    engine_a = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine_a.run_time_range(start, start + timedelta(minutes=3))
    bm = engine_a.bookmark("checkpoint", note="looks stable")

    assert bookmarks_path.exists()

    engine_b = _engine(cfg, repo, builder, mie_engine, fixture_db_path)  # fresh, never run
    loaded = engine_b.bookmarks()
    assert len(loaded) == 1
    assert loaded[0].label == "checkpoint"
    assert loaded[0].timestamp == bm.timestamp

    state = engine_b.goto_bookmark("checkpoint")
    assert state.current_time == bm.timestamp
    assert state.snapshot is not None


def test_determinism_unaffected_by_bookmarks(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    start = datetime(2026, 1, 8, 9, 15, tzinfo=IST)
    end = datetime(2026, 1, 8, 9, 30, tzinfo=IST)

    plain = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    plain_result = plain.run_time_range(start, end)

    bookmarked = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    bookmarked.run_time_range(start, start + timedelta(minutes=5))
    bookmarked.bookmark("checkpoint-1")
    bookmarked.run_time_range(start, start + timedelta(minutes=10))
    bookmarked.bookmark("checkpoint-2", tags=["review"])
    bookmarked_result = bookmarked.run_time_range(start, end)

    assert plain_result.equals_ignoring_timing(bookmarked_result)


# ---------------------------------------------------------------------------
# Optional per-candle store persistence
# ---------------------------------------------------------------------------


def test_store_stores_keeps_per_candle_history(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8), store_stores=True)
    t1 = datetime(2026, 1, 8, 9, 15, tzinfo=IST)
    t2 = datetime(2026, 1, 8, 9, 16, tzinfo=IST)
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine.run_single_candle(t1)
    engine.run_single_candle(t2)

    store_1 = engine.store_at(t1)
    store_2 = engine.store_at(t2)

    assert store_1 is not None
    assert store_2 is not None
    assert store_1 is not store_2

    state = engine.seek(t1)
    assert state.store is store_1


def test_store_stores_disabled_by_default(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = _cfg(nifty_profile, date(2026, 1, 8))
    t = datetime(2026, 1, 8, 9, 15, tzinfo=IST)
    engine = _engine(cfg, repo, builder, mie_engine, fixture_db_path)
    engine.run_single_candle(t)

    assert engine.store_at(t) is None
    assert engine.seek(t).store is None
