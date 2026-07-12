"""Benchmark dataset schemas — ``metadata.yaml``, ``validation.yaml``,
``index.yaml`` (§8, §9, §10).
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .ground_truth import Difficulty, GroundTruthStatus


class BenchmarkStatus(str, Enum):
    CURATED = "CURATED"
    VALIDATED = "VALIDATED"
    LOCKED = "LOCKED"
    DEPRECATED = "DEPRECATED"


# Status model (§ "Status model" table). Keyed by the *from* status; ``None``
# means "no prior status" (a brand-new session). Encodes exactly the table:
# CURATED <-> VALIDATED, either can go to LOCKED or DEPRECATED, LOCKED can go
# anywhere (via explicit unlock) including DEPRECATED, and DEPRECATED is
# terminal -- no row in the table transitions out of it.
_VALID_TRANSITIONS: dict[BenchmarkStatus | None, frozenset[BenchmarkStatus]] = {
    None: frozenset({BenchmarkStatus.CURATED}),
    BenchmarkStatus.CURATED: frozenset(
        {BenchmarkStatus.VALIDATED, BenchmarkStatus.LOCKED, BenchmarkStatus.DEPRECATED}
    ),
    BenchmarkStatus.VALIDATED: frozenset(
        {BenchmarkStatus.CURATED, BenchmarkStatus.LOCKED, BenchmarkStatus.DEPRECATED}
    ),
    BenchmarkStatus.LOCKED: frozenset(
        {BenchmarkStatus.CURATED, BenchmarkStatus.VALIDATED, BenchmarkStatus.DEPRECATED}
    ),
    BenchmarkStatus.DEPRECATED: frozenset(),
}


def is_valid_transition(from_status: BenchmarkStatus | None, to_status: BenchmarkStatus) -> bool:
    """Whether ``from_status -> to_status`` is a legal ``BenchmarkStatus``
    transition per the status model table."""
    return to_status in _VALID_TRANSITIONS.get(from_status, frozenset())


class BenchmarkMetadata(BaseModel):
    """``metadata.yaml`` (§8) — curated categorization + lineage."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0"
    dataset_version: str = Field(min_length=1)
    benchmark_schema_version: str = "1.0"

    session_id: str = Field(min_length=1)
    instrument: str = Field(min_length=1)
    date: date

    categories: list[str] = Field(default_factory=list)
    difficulty: Difficulty
    benchmark_status: BenchmarkStatus
    added_by: str = Field(min_length=1)
    added_at: datetime

    mre_version: str = Field(min_length=1)
    mie_version: str = Field(min_length=1)
    assistant_version: str = Field(min_length=1)

    @model_validator(mode="after")
    def _session_id_matches_instrument_and_date(self) -> BenchmarkMetadata:
        expected = f"{self.instrument}-{self.date.isoformat()}"
        if self.session_id != expected:
            raise ValueError(
                f"session_id {self.session_id!r} does not match instrument/date "
                f"(expected {expected!r})"
            )
        return self


class ValidationRecord(BaseModel):
    """``validation.yaml`` (§9). Populated by PR-2/PR-3; empty here."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0"
    validated: bool = False
    last_validated_at: datetime | None = None
    last_validated_mie_version: str | None = None
    metrics: dict[str, float] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class BenchmarkIndexEntry(BaseModel):
    """One row of ``index.yaml`` (§10)."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)
    instrument: str = Field(min_length=1)
    date: date
    categories: list[str] = Field(default_factory=list)
    difficulty: Difficulty
    ground_truth_status: GroundTruthStatus
    benchmark_status: BenchmarkStatus
    revision: int = Field(ge=1)


class BenchmarkIndex(BaseModel):
    """``index.yaml`` (§10) — always derivable from session files via
    ``benchmark reindex``; never the source of truth by itself."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0"
    dataset_version: str = Field(min_length=1)
    total_sessions: int = Field(ge=0)
    last_updated: datetime
    sessions: list[BenchmarkIndexEntry] = Field(default_factory=list)

    @model_validator(mode="after")
    def _total_matches_sessions(self) -> BenchmarkIndex:
        if self.total_sessions != len(self.sessions):
            raise ValueError(
                f"total_sessions ({self.total_sessions}) does not match len(sessions) "
                f"({len(self.sessions)})"
            )
        return self


__all__ = [
    "BenchmarkStatus",
    "is_valid_transition",
    "BenchmarkMetadata",
    "ValidationRecord",
    "BenchmarkIndexEntry",
    "BenchmarkIndex",
]
