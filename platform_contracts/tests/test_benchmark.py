"""Schema tests: ``BenchmarkMetadata``/``ValidationRecord``/``BenchmarkIndex``
round-trips, drift detection, and ``is_valid_transition`` per the status
model table."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from pydantic import ValidationError

from platform_contracts.benchmark import (
    BenchmarkIndex,
    BenchmarkIndexEntry,
    BenchmarkMetadata,
    BenchmarkStatus,
    ValidationRecord,
    is_valid_transition,
)
from platform_contracts.ground_truth import Difficulty, GroundTruthStatus


def _metadata(**overrides) -> BenchmarkMetadata:
    base = dict(
        dataset_version="1.0",
        session_id="NIFTY-2026-06-17",
        instrument="NIFTY",
        date=date(2026, 6, 17),
        categories=["trend_up", "expiry"],
        difficulty=Difficulty.EASY,
        benchmark_status=BenchmarkStatus.CURATED,
        added_by="rakesh",
        added_at=datetime(2026, 7, 11, 10, 15),
        mre_version="1.0.0",
        mie_version="1.0.0",
        assistant_version="1.0",
    )
    base.update(overrides)
    return BenchmarkMetadata(**base)


def test_metadata_round_trip_through_json() -> None:
    m = _metadata()
    assert BenchmarkMetadata.model_validate_json(m.model_dump_json()) == m


def test_metadata_session_id_drift_rejected() -> None:
    with pytest.raises(ValidationError, match="session_id"):
        _metadata(session_id="BANKNIFTY-2026-06-17")


def test_metadata_unknown_field_rejected() -> None:
    with pytest.raises(ValidationError):
        _metadata(mystery="oops")


def test_validation_record_defaults_and_round_trip() -> None:
    v = ValidationRecord()
    assert v.validated is False
    assert v.metrics == {}
    assert ValidationRecord.model_validate_json(v.model_dump_json()) == v


def _index_entry(**overrides) -> BenchmarkIndexEntry:
    base = dict(
        session_id="NIFTY-2026-06-17",
        instrument="NIFTY",
        date=date(2026, 6, 17),
        categories=["trend_up"],
        difficulty=Difficulty.EASY,
        ground_truth_status=GroundTruthStatus.REVIEWED,
        benchmark_status=BenchmarkStatus.CURATED,
        revision=1,
    )
    base.update(overrides)
    return BenchmarkIndexEntry(**base)


def test_index_round_trip_and_total_matches() -> None:
    entry = _index_entry()
    idx = BenchmarkIndex(
        dataset_version="1.0",
        total_sessions=1,
        last_updated=datetime(2026, 7, 11, 10, 15),
        sessions=[entry],
    )
    assert BenchmarkIndex.model_validate_json(idx.model_dump_json()) == idx


def test_index_total_sessions_mismatch_rejected() -> None:
    entry = _index_entry()
    with pytest.raises(ValidationError, match="total_sessions"):
        BenchmarkIndex(
            dataset_version="1.0",
            total_sessions=2,  # only one entry provided
            last_updated=datetime(2026, 7, 11, 10, 15),
            sessions=[entry],
        )


# ---------------------------------------------------------------------------
# Status transitions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("from_status", "to_status", "expected"),
    [
        (None, BenchmarkStatus.CURATED, True),
        (None, BenchmarkStatus.VALIDATED, False),
        (BenchmarkStatus.CURATED, BenchmarkStatus.VALIDATED, True),
        (BenchmarkStatus.CURATED, BenchmarkStatus.LOCKED, True),
        (BenchmarkStatus.CURATED, BenchmarkStatus.DEPRECATED, True),
        (BenchmarkStatus.CURATED, BenchmarkStatus.CURATED, False),
        (BenchmarkStatus.VALIDATED, BenchmarkStatus.CURATED, True),
        (BenchmarkStatus.VALIDATED, BenchmarkStatus.LOCKED, True),
        (BenchmarkStatus.VALIDATED, BenchmarkStatus.DEPRECATED, True),
        (BenchmarkStatus.LOCKED, BenchmarkStatus.CURATED, True),
        (BenchmarkStatus.LOCKED, BenchmarkStatus.VALIDATED, True),
        (BenchmarkStatus.LOCKED, BenchmarkStatus.DEPRECATED, True),
        (BenchmarkStatus.LOCKED, BenchmarkStatus.LOCKED, False),
        (BenchmarkStatus.DEPRECATED, BenchmarkStatus.CURATED, False),
        (BenchmarkStatus.DEPRECATED, BenchmarkStatus.VALIDATED, False),
        (BenchmarkStatus.DEPRECATED, BenchmarkStatus.LOCKED, False),
        (BenchmarkStatus.DEPRECATED, BenchmarkStatus.DEPRECATED, False),
    ],
)
def test_is_valid_transition(from_status, to_status, expected) -> None:
    assert is_valid_transition(from_status, to_status) is expected
