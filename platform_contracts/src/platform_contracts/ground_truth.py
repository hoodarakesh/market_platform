"""``GroundTruth`` — the human-reviewed label for one benchmark session (§7).

Pydantic v2 treats leading-underscore class attributes as private (never
validated, never serialized) unless declared as real fields with an alias.
Every ``_``-prefixed key in the YAML schema (``_status``, ``_revision``,
``_assistant_version``, ``_reviewer``, ``_reviewed_at``, ``_reasoning``) is
therefore a normal field here, named without the underscore, with
``alias="_..."`` — construct with either name (``populate_by_name=True``),
but always serialize with ``by_alias=True`` to get the underscore keys back
for YAML.
"""

from __future__ import annotations

from datetime import date, datetime, time
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class GroundTruthStatus(str, Enum):
    DRAFT_NEEDS_REVIEW = "draft_needs_review"
    REVIEWED = "reviewed"


class MarketType(str, Enum):
    TREND_UP = "TREND_UP"
    TREND_DOWN = "TREND_DOWN"
    RANGE = "RANGE"
    GAP_UP = "GAP_UP"
    GAP_DOWN = "GAP_DOWN"
    EXPIRY_DRIFT = "EXPIRY_DRIFT"
    EVENT = "EVENT"
    REVERSAL = "REVERSAL"
    MIXED = "MIXED"


class Difficulty(str, Enum):
    EASY = "EASY"
    MEDIUM = "MEDIUM"
    HARD = "HARD"


class GroundTruth(BaseModel):
    """One session's human-reviewed (or assistant-drafted) label set."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    schema_version: str = "1.0"

    status: GroundTruthStatus = Field(alias="_status")
    revision: int = Field(default=1, ge=1, alias="_revision")
    assistant_version: str | None = Field(default=None, alias="_assistant_version")
    reviewer: str | None = Field(default=None, alias="_reviewer")
    reviewed_at: datetime | None = Field(default=None, alias="_reviewed_at")

    instrument: str = Field(min_length=1)
    date: date

    market_type: MarketType
    difficulty: Difficulty

    # Session-level event times, asset-local, null when not applicable.
    actual_open: time | None = None
    actual_orb_end: time | None = None
    actual_breakout: time | None = None
    actual_trend_start: time | None = None
    actual_trend_end: time | None = None
    actual_reversal: time | None = None
    actual_range_start: time | None = None
    actual_range_end: time | None = None
    actual_close: time | None = None

    notes: list[str] = Field(default_factory=list)

    # Only meaningful while status is draft_needs_review; the reviewer
    # removes this when finalizing (see curation/workflow.py).
    reasoning: dict[str, str] | None = Field(default=None, alias="_reasoning")

    @model_validator(mode="after")
    def _reviewed_requires_reviewer_and_timestamp(self) -> GroundTruth:
        if self.status == GroundTruthStatus.REVIEWED:
            if self.reviewer is None:
                raise ValueError("_reviewer must be set when _status is 'reviewed'")
            if self.reviewed_at is None:
                raise ValueError("_reviewed_at must be set when _status is 'reviewed'")
        return self


__all__ = ["GroundTruth", "GroundTruthStatus", "MarketType", "Difficulty"]
