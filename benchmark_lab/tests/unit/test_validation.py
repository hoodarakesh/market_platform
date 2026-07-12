"""``BenchmarkManager.validate_session``/``validate_all`` tests (§CLI:
`benchmark validate`)."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from platform_contracts.benchmark import BenchmarkStatus, ValidationRecord
from platform_contracts.ground_truth import Difficulty, GroundTruth, MarketType

from benchmark_lab.atomic_io import atomic_write_yaml
from benchmark_lab.dataset.manager import BenchmarkManager

SESSION_ID = "NIFTY-2026-06-17"
INSTRUMENT = "NIFTY"
SESSION_DATE = date(2026, 6, 17)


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


def _commit(manager) -> None:
    manager.commit_reviewed(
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


def test_missing_session_reports_error(manager) -> None:
    assert manager.validate_session("NOPE-2026-01-01") == ["session directory missing: NOPE-2026-01-01"]


def test_valid_committed_session_has_no_errors(manager, paths) -> None:
    _commit(manager)
    # commit_reviewed doesn't write replay.json in this test (no replay was
    # run) -- write a stub so we're testing metadata/validation consistency,
    # not incidentally re-discovering that replay.json is missing.
    paths.replay_file(SESSION_ID).write_text("{}")
    assert manager.validate_session(SESSION_ID) == []


def test_missing_replay_json_reported(manager) -> None:
    _commit(manager)
    assert "missing replay.json" in manager.validate_session(SESSION_ID)


def test_malformed_ground_truth_reported(manager, paths) -> None:
    _commit(manager)
    paths.ground_truth_file(SESSION_ID).write_text("market_type: NOT_A_TYPE\n")
    errors = manager.validate_session(SESSION_ID)
    assert any("ground_truth.yaml" in e for e in errors)


def test_reviewed_without_metadata_reported(manager, paths) -> None:
    """A hand-edited dataset where ground_truth.yaml claims reviewed but
    metadata.yaml was never created (bypassing the manager's own API)."""
    from benchmark_lab.atomic_io import atomic_write_yaml as write

    write(
        paths.ground_truth_file(SESSION_ID),
        _reviewed_gt().model_dump(mode="json", by_alias=True),
    )
    errors = manager.validate_session(SESSION_ID)
    assert any("not committed" in e for e in errors)


def test_difficulty_drift_between_metadata_and_ground_truth_reported(manager, paths) -> None:
    _commit(manager)
    metadata = manager.read_metadata(SESSION_ID)
    metadata = metadata.model_copy(update={"difficulty": Difficulty.HARD})
    atomic_write_yaml(paths.metadata_file(SESSION_ID), metadata.model_dump(mode="json"))

    errors = manager.validate_session(SESSION_ID)
    assert any("difficulty" in e for e in errors)


def test_validated_status_without_validated_flag_reported(manager, paths) -> None:
    _commit(manager)
    paths.replay_file(SESSION_ID).write_text("{}")
    metadata = manager.read_metadata(SESSION_ID)
    metadata = metadata.model_copy(update={"benchmark_status": BenchmarkStatus.VALIDATED})
    atomic_write_yaml(paths.metadata_file(SESSION_ID), metadata.model_dump(mode="json"))
    atomic_write_yaml(
        paths.validation_file(SESSION_ID), ValidationRecord(validated=False).model_dump(mode="json")
    )

    errors = manager.validate_session(SESSION_ID)
    assert any("VALIDATED" in e for e in errors)


def test_validate_all_only_reports_invalid_sessions(manager, paths) -> None:
    _commit(manager)
    paths.replay_file(SESSION_ID).write_text("{}")
    assert manager.validate_all() == {}


def test_malformed_metadata_reported(manager, paths) -> None:
    _commit(manager)
    paths.replay_file(SESSION_ID).write_text("{}")
    paths.metadata_file(SESSION_ID).write_text("benchmark_status: NOT_A_STATUS\n")

    errors = manager.validate_session(SESSION_ID)
    assert any("metadata.yaml" in e for e in errors)


def test_malformed_validation_reported(manager, paths) -> None:
    _commit(manager)
    paths.replay_file(SESSION_ID).write_text("{}")
    paths.validation_file(SESSION_ID).write_text("validated: not_a_bool\n")

    errors = manager.validate_session(SESSION_ID)
    assert any("validation.yaml" in e for e in errors)

    paths.ground_truth_file(SESSION_ID).write_text("market_type: NOT_A_TYPE\n")
    results = manager.validate_all()
    assert SESSION_ID in results
