"""``index.yaml`` read/write + rebuild-from-disk (§10).

``index.yaml`` is always derivable from session files — ``rebuild_index()``
scans ``sessions/`` from scratch and never trusts a stale index. Only
sessions whose ground truth is ``reviewed`` appear — draft sessions must
never enter benchmark metrics (platform invariant #3).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from platform_contracts.benchmark import (
    BenchmarkIndex,
    BenchmarkIndexEntry,
    BenchmarkMetadata,
    BenchmarkStatus,
)
from platform_contracts.ground_truth import GroundTruth, GroundTruthStatus

from ..atomic_io import atomic_write_yaml, read_yaml

if TYPE_CHECKING:
    from ..clock import Clock
    from .paths import BenchmarkPaths


def read_index(paths: BenchmarkPaths) -> BenchmarkIndex:
    return BenchmarkIndex.model_validate(read_yaml(paths.index_file))


def write_index(paths: BenchmarkPaths, index: BenchmarkIndex) -> None:
    atomic_write_yaml(paths.index_file, index.model_dump(mode="json"))


def rebuild_index(paths: BenchmarkPaths, *, dataset_version: str, clock: Clock) -> BenchmarkIndex:
    """Rebuild ``index.yaml`` from scratch by scanning ``sessions/``.

    Also demotes VALIDATED -> CURATED for any session whose metadata
    ``dataset_version`` is behind ``dataset_version`` (the automatic
    "VALIDATED -> CURATED" row in the status model table) and persists that
    demotion back to the session's own ``metadata.yaml`` — the index is a
    derived view, not where state actually lives.
    """
    entries: list[BenchmarkIndexEntry] = []
    for session_id in paths.existing_session_ids():
        metadata_path = paths.metadata_file(session_id)
        ground_truth_path = paths.ground_truth_file(session_id)
        if not metadata_path.exists() or not ground_truth_path.exists():
            # Not yet committed (draft-only session) -- never in the index.
            continue

        metadata = BenchmarkMetadata.model_validate(read_yaml(metadata_path))
        ground_truth = GroundTruth.model_validate(read_yaml(ground_truth_path))
        if ground_truth.status != GroundTruthStatus.REVIEWED:
            continue

        benchmark_status = metadata.benchmark_status
        if (
            benchmark_status == BenchmarkStatus.VALIDATED
            and metadata.dataset_version != dataset_version
        ):
            benchmark_status = BenchmarkStatus.CURATED
            metadata = metadata.model_copy(update={"benchmark_status": benchmark_status})
            atomic_write_yaml(metadata_path, metadata.model_dump(mode="json"))

        entries.append(
            BenchmarkIndexEntry(
                session_id=session_id,
                instrument=metadata.instrument,
                date=metadata.date,
                categories=metadata.categories,
                difficulty=metadata.difficulty,
                ground_truth_status=ground_truth.status,
                benchmark_status=benchmark_status,
                revision=ground_truth.revision,
            )
        )

    entries.sort(key=lambda e: e.session_id)
    index = BenchmarkIndex(
        dataset_version=dataset_version,
        total_sessions=len(entries),
        last_updated=clock.now(),
        sessions=entries,
    )
    write_index(paths, index)
    return index


__all__ = ["read_index", "write_index", "rebuild_index"]
