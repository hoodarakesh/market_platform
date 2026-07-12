"""Schema tests: ``GroundTruth`` round-trips, required fields, enum values,
and the reviewed-requires-reviewer validation rule."""

from __future__ import annotations

from datetime import date, datetime, time

import pytest
from pydantic import ValidationError

from platform_contracts.ground_truth import Difficulty, GroundTruth, GroundTruthStatus, MarketType


def _draft(**overrides) -> GroundTruth:
    base = dict(
        _status="draft_needs_review",
        _assistant_version="1.0",
        instrument="NIFTY",
        date=date(2026, 6, 17),
        market_type=MarketType.TREND_UP,
        difficulty=Difficulty.EASY,
        actual_open=time(9, 15),
        actual_close=time(15, 30),
        notes=["Strong ORB"],
        _reasoning={"market_type": "close_end - open_start = +0.72%"},
    )
    base.update(overrides)
    return GroundTruth(**base)


def test_round_trip_through_json() -> None:
    gt = _draft()
    dumped = gt.model_dump_json(by_alias=True)
    reloaded = GroundTruth.model_validate_json(dumped)
    assert reloaded == gt


def test_underscore_aliases_appear_in_dump() -> None:
    gt = _draft()
    dumped = gt.model_dump(by_alias=True)
    assert "_status" in dumped
    assert "_reasoning" in dumped
    assert "_assistant_version" in dumped
    assert "status" not in dumped  # only the alias, not the field name


def test_missing_required_field_rejected() -> None:
    with pytest.raises(ValidationError):
        GroundTruth(
            _status="draft_needs_review",
            date=date(2026, 6, 17),
            market_type=MarketType.TREND_UP,
            difficulty=Difficulty.EASY,
            # instrument missing
        )


def test_invalid_enum_value_rejected() -> None:
    with pytest.raises(ValidationError):
        _draft(market_type="NOT_A_MARKET_TYPE")


def test_unknown_field_rejected() -> None:
    with pytest.raises(ValidationError):
        _draft(mystery_field="oops")


def test_reviewed_without_reviewer_rejected() -> None:
    with pytest.raises(ValidationError, match="_reviewer"):
        _draft(_status="reviewed", _reasoning=None)


def test_reviewed_without_reviewed_at_rejected() -> None:
    with pytest.raises(ValidationError, match="_reviewed_at"):
        _draft(_status="reviewed", _reviewer="rakesh", _reasoning=None)


def test_reviewed_with_reviewer_and_timestamp_accepted() -> None:
    gt = _draft(
        _status="reviewed",
        _reviewer="rakesh",
        _reviewed_at=datetime(2026, 6, 18, 10, 0),
        _reasoning=None,
    )
    assert gt.status == GroundTruthStatus.REVIEWED
    assert gt.reviewer == "rakesh"


def test_draft_does_not_require_reviewer() -> None:
    gt = _draft()  # _status defaults to draft in the helper
    assert gt.status == GroundTruthStatus.DRAFT_NEEDS_REVIEW
    assert gt.reviewer is None
