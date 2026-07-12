"""``BenchmarkManager`` tests -- commit/update lifecycle, status
transitions, remove, and reindex."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from platform_contracts.benchmark import BenchmarkStatus
from platform_contracts.ground_truth import Difficulty, GroundTruth, MarketType

from benchmark_lab.curation.workflow import review_session
from benchmark_lab.dataset.manager import BenchmarkManager
from benchmark_lab.errors import (
    InvalidTransitionError,
    SessionExistsError,
    SessionLockedError,
    SessionNotFoundError,
)

SESSION_ID = "NIFTY-2026-06-17"
INSTRUMENT = "NIFTY"
SESSION_DATE = date(2026, 6, 17)


def _draft_gt(**overrides) -> GroundTruth:
    base = dict(
        _status="draft_needs_review",
        _assistant_version="1.0",
        instrument=INSTRUMENT,
        date=SESSION_DATE,
        market_type=MarketType.TREND_UP,
        difficulty=Difficulty.EASY,
        _reasoning={"market_type": "because"},
    )
    base.update(overrides)
    return GroundTruth(**base)


def _reviewed_gt(**overrides) -> GroundTruth:
    base = dict(
        _status="reviewed",
        _reviewer="rakesh",
        _reviewed_at=datetime(2026, 7, 11, 10, 0),
        instrument=INSTRUMENT,
        date=SESSION_DATE,
        market_type=MarketType.TREND_UP,
        difficulty=Difficulty.EASY,
    )
    base.update(overrides)
    return GroundTruth(**base)


@pytest.fixture
def manager(paths, fixed_clock) -> BenchmarkManager:
    return BenchmarkManager(paths, fixed_clock, dataset_version="1.0")


# ---------------------------------------------------------------------------
# write_draft
# ---------------------------------------------------------------------------


def test_write_draft_creates_ground_truth_and_replay_but_no_metadata(manager, paths) -> None:
    manager.write_draft(SESSION_ID, _draft_gt(), {"summary": {}}, {"knowledge": True})

    assert paths.ground_truth_file(SESSION_ID).exists()
    assert paths.replay_file(SESSION_ID).exists()
    assert paths.replay_knowledge_file(SESSION_ID).exists()
    assert not paths.metadata_file(SESSION_ID).exists()
    assert not manager.is_committed(SESSION_ID)


def test_write_draft_rejects_reviewed_ground_truth(manager) -> None:
    with pytest.raises(ValueError, match="draft"):
        manager.write_draft(SESSION_ID, _reviewed_gt(), {}, None)


def test_draft_session_absent_from_index(manager, paths) -> None:
    manager.write_draft(SESSION_ID, _draft_gt(), {"summary": {}}, None)
    index = manager.reindex()
    assert index.sessions == []
    assert index.total_sessions == 0


# ---------------------------------------------------------------------------
# commit_reviewed
# ---------------------------------------------------------------------------


def test_commit_reviewed_creates_metadata_and_enters_index(manager, paths) -> None:
    metadata = manager.commit_reviewed(
        SESSION_ID,
        INSTRUMENT,
        SESSION_DATE,
        _reviewed_gt(),
        categories=["trend_up"],
        added_by="rakesh",
        mre_version="1.0.0",
        mie_version="1.0.0",
        assistant_version="1.0",
    )
    assert metadata.benchmark_status == BenchmarkStatus.CURATED
    assert manager.is_committed(SESSION_ID)
    assert paths.validation_file(SESSION_ID).exists()

    index = manager.reindex()
    assert index.total_sessions == 1
    assert index.sessions[0].session_id == SESSION_ID
    assert index.sessions[0].benchmark_status == BenchmarkStatus.CURATED


def test_commit_reviewed_requires_reviewed_status(manager) -> None:
    with pytest.raises(ValueError, match="reviewed"):
        manager.commit_reviewed(
            SESSION_ID,
            INSTRUMENT,
            SESSION_DATE,
            _draft_gt(),
            categories=[],
            added_by="rakesh",
            mre_version="1.0.0",
            mie_version="1.0.0",
            assistant_version="1.0",
        )


def test_commit_reviewed_twice_raises_session_exists(manager) -> None:
    kwargs = dict(
        categories=[],
        added_by="rakesh",
        mre_version="1.0.0",
        mie_version="1.0.0",
        assistant_version="1.0",
    )
    manager.commit_reviewed(SESSION_ID, INSTRUMENT, SESSION_DATE, _reviewed_gt(), **kwargs)
    with pytest.raises(SessionExistsError):
        manager.commit_reviewed(SESSION_ID, INSTRUMENT, SESSION_DATE, _reviewed_gt(), **kwargs)


# ---------------------------------------------------------------------------
# update_reviewed
# ---------------------------------------------------------------------------


def _commit(manager, gt=None) -> None:
    manager.commit_reviewed(
        SESSION_ID,
        INSTRUMENT,
        SESSION_DATE,
        gt or _reviewed_gt(),
        categories=["trend_up"],
        added_by="rakesh",
        mre_version="1.0.0",
        mie_version="1.0.0",
        assistant_version="1.0",
    )


def test_update_reviewed_requires_revision_bump(manager) -> None:
    _commit(manager)
    changed = _reviewed_gt(notes=["a new observation"])  # revision still 1
    with pytest.raises(ValueError, match="_revision"):
        manager.update_reviewed(SESSION_ID, changed)


def test_update_reviewed_archives_previous_version(manager, paths) -> None:
    _commit(manager)
    changed = _reviewed_gt(notes=["a new observation"], _revision=2)
    manager.update_reviewed(SESSION_ID, changed)

    archived = paths.history_revision_file(SESSION_ID, 1)
    assert archived.exists()
    current = manager.read_ground_truth(SESSION_ID)
    assert current.revision == 2
    assert current.notes == ["a new observation"]


def test_update_reviewed_noop_when_unchanged(manager, paths) -> None:
    _commit(manager)
    manager.update_reviewed(SESSION_ID, _reviewed_gt())  # identical content, same revision
    assert not paths.history_dir(SESSION_ID).exists()


def test_update_reviewed_syncs_difficulty_into_metadata(manager) -> None:
    _commit(manager)
    changed = _reviewed_gt(difficulty=Difficulty.HARD, _revision=2)
    manager.update_reviewed(SESSION_ID, changed)
    metadata = manager.read_metadata(SESSION_ID)
    assert metadata.difficulty is Difficulty.HARD


def test_update_reviewed_before_commit_raises(manager) -> None:
    with pytest.raises(SessionNotFoundError):
        manager.update_reviewed(SESSION_ID, _reviewed_gt(_revision=2))


def test_update_reviewed_rejects_draft(manager) -> None:
    _commit(manager)
    with pytest.raises(ValueError, match="reviewed"):
        manager.update_reviewed(SESSION_ID, _draft_gt())


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------


def test_read_validation_none_when_missing(manager) -> None:
    _commit(manager)
    manager.paths.validation_file(SESSION_ID).unlink()
    assert manager.read_validation(SESSION_ID) is None


def test_read_replay(manager, paths) -> None:
    _commit(manager)
    paths.replay_file(SESSION_ID).write_text('{"summary": {"total_candles": 375}}')
    assert manager.read_replay(SESSION_ID) == {"summary": {"total_candles": 375}}


def test_read_replay_knowledge_none_when_missing(manager) -> None:
    _commit(manager)
    assert manager.read_replay_knowledge(SESSION_ID) is None


# ---------------------------------------------------------------------------
# lock / unlock / deprecate
# ---------------------------------------------------------------------------


def test_lock_uncommitted_session_raises(manager) -> None:
    with pytest.raises(SessionNotFoundError):
        manager.lock(SESSION_ID)


def test_lock_from_deprecated_raises(manager) -> None:
    _commit(manager)
    manager.deprecate(SESSION_ID, reason="x")
    with pytest.raises(InvalidTransitionError):
        manager.lock(SESSION_ID)


def test_lock_then_unlock(manager) -> None:
    _commit(manager)
    manager.lock(SESSION_ID)
    assert manager.read_metadata(SESSION_ID).benchmark_status == BenchmarkStatus.LOCKED

    manager.unlock(SESSION_ID, reason="needed a fix")
    assert manager.read_metadata(SESSION_ID).benchmark_status == BenchmarkStatus.CURATED


def test_unlock_without_lock_raises(manager) -> None:
    _commit(manager)
    with pytest.raises(InvalidTransitionError):
        manager.unlock(SESSION_ID, reason="x")


def test_deprecate_from_locked_bypasses_lock(manager) -> None:
    _commit(manager)
    manager.lock(SESSION_ID)
    manager.deprecate(SESSION_ID, reason="superseded")
    assert manager.read_metadata(SESSION_ID).benchmark_status == BenchmarkStatus.DEPRECATED


def test_deprecate_from_deprecated_raises(manager) -> None:
    _commit(manager)
    manager.deprecate(SESSION_ID, reason="first")
    with pytest.raises(InvalidTransitionError):
        manager.deprecate(SESSION_ID, reason="second")


def test_deprecated_session_flagged_but_not_dropped_from_index(manager) -> None:
    """"Removed from active queries" is a query-time filter (CLI `list`),
    not an index-membership rule -- the index stays a complete, derivable
    record of every committed session regardless of status."""
    _commit(manager)
    manager.deprecate(SESSION_ID, reason="x")
    index = manager.reindex()
    statuses = {e.session_id: e.benchmark_status for e in index.sessions}
    assert statuses[SESSION_ID] == BenchmarkStatus.DEPRECATED


# ---------------------------------------------------------------------------
# remove
# ---------------------------------------------------------------------------


def test_remove_deletes_session_and_reindexes(manager, paths) -> None:
    _commit(manager)
    manager.remove(SESSION_ID)
    assert not paths.session_dir(SESSION_ID).exists()
    index = manager.reindex()
    assert index.sessions == []


def test_remove_locked_session_raises(manager) -> None:
    _commit(manager)
    manager.lock(SESSION_ID)
    with pytest.raises(SessionLockedError):
        manager.remove(SESSION_ID)


def test_remove_missing_session_raises(manager) -> None:
    with pytest.raises(SessionNotFoundError):
        manager.remove(SESSION_ID)


def test_remove_draft_only_session_allowed(manager, paths) -> None:
    manager.write_draft(SESSION_ID, _draft_gt(), {"summary": {}}, None)
    manager.remove(SESSION_ID)
    assert not paths.session_dir(SESSION_ID).exists()


# ---------------------------------------------------------------------------
# reindex: VALIDATED -> CURATED demotion on dataset_version bump
# ---------------------------------------------------------------------------


def test_reindex_demotes_validated_on_dataset_version_bump(paths, fixed_clock) -> None:
    manager_v1 = BenchmarkManager(paths, fixed_clock, dataset_version="1.0")
    _commit(manager_v1)
    metadata = manager_v1.read_metadata(SESSION_ID)
    from benchmark_lab.atomic_io import atomic_write_yaml

    metadata = metadata.model_copy(update={"benchmark_status": BenchmarkStatus.VALIDATED})
    atomic_write_yaml(paths.metadata_file(SESSION_ID), metadata.model_dump(mode="json"))

    manager_v2 = BenchmarkManager(paths, fixed_clock, dataset_version="2.0")
    index = manager_v2.reindex()

    assert index.sessions[0].benchmark_status == BenchmarkStatus.CURATED
    assert manager_v2.read_metadata(SESSION_ID).benchmark_status == BenchmarkStatus.CURATED


# ---------------------------------------------------------------------------
# review_session: the SessionNotFoundError path needs no live replay --
# it's checked before any replay/editor work happens.
# ---------------------------------------------------------------------------


def test_review_session_missing_ground_truth_raises(manager) -> None:
    with pytest.raises(SessionNotFoundError):
        review_session(
            "NOPE-2026-01-01",
            paths=manager.paths,
            manager=manager,
            asset_profile=None,
            added_by="rakesh",
            mre_version="1.0.0",
            mie_version="1.0.0",
            assistant_version="1.0",
        )
