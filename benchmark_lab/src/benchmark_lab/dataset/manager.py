"""``BenchmarkManager`` — session CRUD + status transitions (§CLI commands).

Two ways a session's ground truth reaches disk:

- **Draft** (``write_draft``): ``add``/``add-batch``/``review`` while still
  unreviewed. Only ``ground_truth.yaml`` + replay artifacts are written —
  no ``metadata.yaml``, so the session is invisible to the index (platform
  invariant #3: draft sessions never enter benchmark metrics).
- **Reviewed** (``commit_reviewed`` the first time, ``update_reviewed``
  after): writes/updates ``metadata.yaml`` too and triggers a reindex. A
  session's ``metadata.yaml`` existing *is* what "entered the dataset"
  means here — there's no separate flag for it.

Every write goes through ``atomic_io`` (tmp-then-rename); every path goes
through ``BenchmarkPaths``.
"""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING, Any

from platform_contracts.benchmark import (
    BenchmarkIndex,
    BenchmarkMetadata,
    BenchmarkStatus,
    ValidationRecord,
    is_valid_transition,
)
from platform_contracts.ground_truth import GroundTruth, GroundTruthStatus
from pydantic import ValidationError

from ..atomic_io import atomic_write_json, atomic_write_yaml, read_json, read_yaml
from ..errors import (
    InvalidTransitionError,
    SessionExistsError,
    SessionLockedError,
    SessionNotFoundError,
)
from . import index as index_module

if TYPE_CHECKING:
    from datetime import date

    from ..clock import Clock
    from .paths import BenchmarkPaths


class BenchmarkManager:
    def __init__(self, paths: BenchmarkPaths, clock: Clock, dataset_version: str) -> None:
        self.paths = paths
        self.clock = clock
        self.dataset_version = dataset_version

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    def read_ground_truth(self, session_id: str) -> GroundTruth:
        path = self.paths.ground_truth_file(session_id)
        if not path.exists():
            raise SessionNotFoundError(f"no session {session_id!r} (missing ground_truth.yaml)")
        return GroundTruth.model_validate(read_yaml(path))

    def read_metadata(self, session_id: str) -> BenchmarkMetadata | None:
        path = self.paths.metadata_file(session_id)
        if not path.exists():
            return None
        return BenchmarkMetadata.model_validate(read_yaml(path))

    def read_validation(self, session_id: str) -> ValidationRecord | None:
        path = self.paths.validation_file(session_id)
        if not path.exists():
            return None
        return ValidationRecord.model_validate(read_yaml(path))

    def read_replay(self, session_id: str) -> dict[str, Any]:
        return read_json(self.paths.replay_file(session_id))

    def read_replay_knowledge(self, session_id: str) -> dict[str, Any] | None:
        path = self.paths.replay_knowledge_file(session_id)
        if not path.exists():
            return None
        return read_json(path)

    def is_committed(self, session_id: str) -> bool:
        """A session has "entered the dataset" once ``metadata.yaml``
        exists — that's the one fact that distinguishes a draft from a
        curated session."""
        return self.paths.metadata_file(session_id).exists()

    # ------------------------------------------------------------------
    # Draft writes (add / add-batch / review-while-still-draft)
    # ------------------------------------------------------------------

    def write_draft(
        self,
        session_id: str,
        ground_truth: GroundTruth,
        replay_json: dict[str, Any],
        replay_knowledge_json: dict[str, Any] | None,
    ) -> None:
        if ground_truth.status != GroundTruthStatus.DRAFT_NEEDS_REVIEW:
            raise ValueError("write_draft expects a draft (_status=draft_needs_review)")
        atomic_write_yaml(
            self.paths.ground_truth_file(session_id),
            ground_truth.model_dump(mode="json", by_alias=True),
        )
        atomic_write_json(self.paths.replay_file(session_id), replay_json)
        if replay_knowledge_json is not None:
            atomic_write_json(self.paths.replay_knowledge_file(session_id), replay_knowledge_json)

    # ------------------------------------------------------------------
    # Committing reviewed ground truth
    # ------------------------------------------------------------------

    def commit_reviewed(
        self,
        session_id: str,
        instrument: str,
        session_date: date,
        ground_truth: GroundTruth,
        *,
        categories: list[str],
        added_by: str,
        mre_version: str,
        mie_version: str,
        assistant_version: str,
    ) -> BenchmarkMetadata:
        """First-time commit: draft (or hand-written) reviewed ground truth
        enters the dataset. Refuses if the session is already committed —
        use ``update_reviewed`` for that."""
        if ground_truth.status != GroundTruthStatus.REVIEWED:
            raise ValueError("commit_reviewed requires _status=reviewed")
        if self.is_committed(session_id):
            raise SessionExistsError(
                f"session {session_id!r} is already committed; use update_reviewed()"
            )

        atomic_write_yaml(
            self.paths.ground_truth_file(session_id),
            ground_truth.model_dump(mode="json", by_alias=True),
        )
        metadata = BenchmarkMetadata(
            dataset_version=self.dataset_version,
            session_id=session_id,
            instrument=instrument,
            date=session_date,
            categories=categories,
            difficulty=ground_truth.difficulty,
            benchmark_status=BenchmarkStatus.CURATED,
            added_by=added_by,
            added_at=self.clock.now(),
            mre_version=mre_version,
            mie_version=mie_version,
            assistant_version=assistant_version,
        )
        atomic_write_yaml(self.paths.metadata_file(session_id), metadata.model_dump(mode="json"))
        if not self.paths.validation_file(session_id).exists():
            atomic_write_yaml(
                self.paths.validation_file(session_id),
                ValidationRecord().model_dump(mode="json"),
            )
        self.reindex()
        return metadata

    def update_reviewed(self, session_id: str, new_ground_truth: GroundTruth) -> None:
        """Modify an already-committed, already-reviewed session.

        Immutability rule: the previous version is archived to
        ``history/rev-<old_revision>.yaml`` and ``_revision`` must be
        strictly greater than what's on disk. A no-op edit (identical
        content) is allowed without a revision bump.
        """
        if not self.is_committed(session_id):
            raise SessionNotFoundError(
                f"session {session_id!r} is not yet committed; use commit_reviewed()"
            )
        if new_ground_truth.status != GroundTruthStatus.REVIEWED:
            raise ValueError("update_reviewed requires _status=reviewed")

        old = self.read_ground_truth(session_id)
        # `exclude` keys are Python field names, not aliases -- "revision",
        # not "_revision".
        old_content = old.model_dump(mode="json", by_alias=True, exclude={"revision"})
        new_content = new_ground_truth.model_dump(mode="json", by_alias=True, exclude={"revision"})
        if old_content == new_content:
            return  # unchanged -- no revision bump needed

        if new_ground_truth.revision <= old.revision:
            raise ValueError(
                f"_revision must increase when modifying a reviewed session "
                f"(was {old.revision}, got {new_ground_truth.revision})"
            )

        self.paths.history_dir(session_id).mkdir(parents=True, exist_ok=True)
        atomic_write_yaml(
            self.paths.history_revision_file(session_id, old.revision),
            old.model_dump(mode="json", by_alias=True),
        )
        atomic_write_yaml(
            self.paths.ground_truth_file(session_id),
            new_ground_truth.model_dump(mode="json", by_alias=True),
        )

        metadata = self.read_metadata(session_id)
        if metadata is not None and metadata.difficulty != new_ground_truth.difficulty:
            metadata = metadata.model_copy(update={"difficulty": new_ground_truth.difficulty})
            atomic_write_yaml(
                self.paths.metadata_file(session_id), metadata.model_dump(mode="json")
            )

        self.reindex()

    # ------------------------------------------------------------------
    # Status transitions
    # ------------------------------------------------------------------

    def _require_metadata(self, session_id: str) -> BenchmarkMetadata:
        metadata = self.read_metadata(session_id)
        if metadata is None:
            raise SessionNotFoundError(f"session {session_id!r} is not committed")
        return metadata

    def _transition(self, session_id: str, to_status: BenchmarkStatus, note: str) -> None:
        metadata = self._require_metadata(session_id)
        if not is_valid_transition(metadata.benchmark_status, to_status):
            raise InvalidTransitionError(
                f"{metadata.benchmark_status.value} -> {to_status.value} is not a valid "
                "benchmark_status transition"
            )
        metadata = metadata.model_copy(update={"benchmark_status": to_status})
        atomic_write_yaml(self.paths.metadata_file(session_id), metadata.model_dump(mode="json"))
        validation = self.read_validation(session_id) or ValidationRecord()
        validation = validation.model_copy(
            update={"notes": [*validation.notes, f"{self.clock.now().isoformat()} {note}"]}
        )
        atomic_write_yaml(self.paths.validation_file(session_id), validation.model_dump(mode="json"))
        self.reindex()

    def lock(self, session_id: str) -> None:
        self._transition(session_id, BenchmarkStatus.LOCKED, note="locked")

    def unlock(self, session_id: str, reason: str) -> None:
        metadata = self._require_metadata(session_id)
        if metadata.benchmark_status != BenchmarkStatus.LOCKED:
            raise InvalidTransitionError(f"session {session_id!r} is not LOCKED")
        # The status model records "LOCKED -> Any" without a stored
        # pre-lock status to restore; CURATED is the safe default and
        # forces re-validation rather than silently trusting a stale one.
        self._transition(session_id, BenchmarkStatus.CURATED, note=f"unlocked: {reason}")

    def deprecate(self, session_id: str, reason: str) -> None:
        # "Any -> DEPRECATED" per the status model table -- deliberately
        # bypasses the lock (deprecating doesn't modify session *content*,
        # only its participation in active queries), which is already
        # exactly what _transition()'s is_valid_transition() check allows.
        self._transition(session_id, BenchmarkStatus.DEPRECATED, note=f"deprecated: {reason}")

    def remove(self, session_id: str) -> None:
        session_dir = self.paths.session_dir(session_id)
        if not session_dir.exists():
            raise SessionNotFoundError(f"no session {session_id!r}")
        metadata = self.read_metadata(session_id)
        if metadata is not None and metadata.benchmark_status == BenchmarkStatus.LOCKED:
            raise SessionLockedError(f"session {session_id!r} is LOCKED; unlock before removing")
        shutil.rmtree(session_dir)
        self.reindex()

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def validate_session(self, session_id: str) -> list[str]:
        """Schema + cross-file consistency checks for one session.
        Empty list means valid. Never raises for a malformed session --
        that's exactly what this reports."""
        errors: list[str] = []
        session_dir = self.paths.session_dir(session_id)
        if not session_dir.exists():
            return [f"session directory missing: {session_id}"]

        gt_path = self.paths.ground_truth_file(session_id)
        if not gt_path.exists():
            return ["missing ground_truth.yaml"]

        try:
            ground_truth = GroundTruth.model_validate(read_yaml(gt_path))
        except ValidationError as e:
            return [f"ground_truth.yaml: {e}"]

        metadata_path = self.paths.metadata_file(session_id)
        if ground_truth.status == GroundTruthStatus.REVIEWED and not metadata_path.exists():
            errors.append(
                "ground truth is reviewed but metadata.yaml is missing (not committed)"
            )

        if not metadata_path.exists():
            return errors

        try:
            metadata = BenchmarkMetadata.model_validate(read_yaml(metadata_path))
        except ValidationError as e:
            errors.append(f"metadata.yaml: {e}")
            return errors

        if metadata.difficulty != ground_truth.difficulty:
            errors.append(
                f"metadata.difficulty ({metadata.difficulty.value}) != "
                f"ground_truth.difficulty ({ground_truth.difficulty.value})"
            )

        for name, path in (
            ("validation.yaml", self.paths.validation_file(session_id)),
            ("replay.json", self.paths.replay_file(session_id)),
        ):
            if not path.exists():
                errors.append(f"missing {name}")

        validation_path = self.paths.validation_file(session_id)
        if validation_path.exists():
            try:
                validation = ValidationRecord.model_validate(read_yaml(validation_path))
            except ValidationError as e:
                errors.append(f"validation.yaml: {e}")
                validation = None
            if (
                validation is not None
                and metadata.benchmark_status == BenchmarkStatus.VALIDATED
                and not validation.validated
            ):
                errors.append(
                    "benchmark_status is VALIDATED but validation.yaml.validated is False"
                )

        return errors

    def validate_all(self) -> dict[str, list[str]]:
        results: dict[str, list[str]] = {}
        for session_id in self.paths.existing_session_ids():
            errors = self.validate_session(session_id)
            if errors:
                results[session_id] = errors
        return results

    # ------------------------------------------------------------------
    # Index
    # ------------------------------------------------------------------

    def reindex(self) -> BenchmarkIndex:
        return index_module.rebuild_index(
            self.paths, dataset_version=self.dataset_version, clock=self.clock
        )


__all__ = ["BenchmarkManager"]
