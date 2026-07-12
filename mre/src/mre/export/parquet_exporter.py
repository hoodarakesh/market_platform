"""Parquet export of a replay timeline's snapshots (§4, §22 M7).

Same row shape as the CSV exporter (see ``_rows.py``) — the full snapshot
round-trips via the ``snapshot_json`` column.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd
from mie.contracts import MarketSnapshot

from ._rows import ROW_FIELDS, snapshot_to_row

if TYPE_CHECKING:
    from ..contracts import ReplayTimeline


def export_snapshots_parquet(timeline: ReplayTimeline, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [snapshot_to_row(s) for s in timeline.snapshots]
    df = pd.DataFrame(rows, columns=list(ROW_FIELDS))
    df.to_parquet(path, index=False)
    return path


def import_snapshots_parquet(path: str | Path) -> list[MarketSnapshot]:
    df = pd.read_parquet(path)
    return [MarketSnapshot.model_validate_json(v) for v in df["snapshot_json"]]


__all__ = ["export_snapshots_parquet", "import_snapshots_parquet"]
