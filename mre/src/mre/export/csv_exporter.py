"""CSV export of a replay timeline's snapshots (§4, §22 M7).

See ``_rows.py`` for the row shape — the full snapshot round-trips via the
``snapshot_json`` column; the other columns are spreadsheet convenience only.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import TYPE_CHECKING

from mie.contracts import MarketSnapshot

from ._rows import ROW_FIELDS, snapshot_to_row

if TYPE_CHECKING:
    from ..contracts import ReplayTimeline


def export_snapshots_csv(timeline: ReplayTimeline, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=ROW_FIELDS)
        writer.writeheader()
        for snapshot in timeline.snapshots:
            writer.writerow(snapshot_to_row(snapshot))
    return path


def import_snapshots_csv(path: str | Path) -> list[MarketSnapshot]:
    with Path(path).open(newline="") as f:
        reader = csv.DictReader(f)
        return [MarketSnapshot.model_validate_json(row["snapshot_json"]) for row in reader]


__all__ = ["export_snapshots_csv", "import_snapshots_csv"]
