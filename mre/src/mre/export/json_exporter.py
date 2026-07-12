"""JSON export of a full ``ReplayResult`` (§4, §22 M7).

The only format that round-trips everything — manifest, config, summary,
health, benchmarks, knowledge, timeline — losslessly in one file, since
pydantic's own JSON codec already handles every nested model here.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..contracts import ReplayResult


def export_result_json(result: ReplayResult, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(result.model_dump_json(indent=2))
    return path


def import_result_json(path: str | Path) -> ReplayResult:
    from ..contracts import ReplayResult

    return ReplayResult.model_validate_json(Path(path).read_text())


__all__ = ["export_result_json", "import_result_json"]
