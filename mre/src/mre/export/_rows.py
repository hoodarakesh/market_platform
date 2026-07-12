"""Shared row shape for the CSV and Parquet exporters (§4, §22 M7).

Both formats represent one row per snapshot. A handful of convenience
columns (regime, confidence, ...) support quick spreadsheet filtering
without parsing anything; the full ``MarketSnapshot`` — including nested
fields like ``risk`` and ``recommended_strategies`` a flat format can't
represent as columns — survives losslessly in ``snapshot_json``, which is
the only column either importer actually reads back.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from mie.contracts import MarketSnapshot

ROW_FIELDS = (
    "snapshot_id",
    "sequence",
    "timestamp",
    "market_regime",
    "confidence",
    "market_quality",
    "trade_allowed",
    "snapshot_json",
)


def snapshot_to_row(snapshot: MarketSnapshot) -> dict[str, Any]:
    return {
        "snapshot_id": snapshot.snapshot_id,
        "sequence": snapshot.sequence,
        "timestamp": snapshot.timestamp.isoformat(),
        "market_regime": snapshot.market_regime.value,
        "confidence": snapshot.confidence,
        "market_quality": snapshot.market_quality,
        "trade_allowed": snapshot.trade_allowed,
        "snapshot_json": snapshot.model_dump_json(),
    }


__all__ = ["ROW_FIELDS", "snapshot_to_row"]
