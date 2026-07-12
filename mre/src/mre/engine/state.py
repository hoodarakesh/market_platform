"""``TimeTravelState`` — the point-in-time view returned by ``seek()`` /
``goto_bookmark()`` (§11).

Same shape as the base replay cursor (``current_time``, ``sequence``,
``snapshot``, ``store``) plus this milestone's additions: the
``DecisionTrace`` for that candle (when tracing is enabled) and the
``Bookmark`` that names this point, if one exists at this exact timestamp.
"""

from __future__ import annotations

from datetime import datetime

from mie.contracts import MarketSnapshot
from mie.feature_store import MarketFeatureStore
from pydantic import BaseModel, ConfigDict, Field

from ..contracts import Bookmark, DecisionTrace


class TimeTravelState(BaseModel):
    """A frozen view of "where the replay is" at some timestamp."""

    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True)

    current_time: datetime
    sequence: int = Field(ge=0)
    snapshot: MarketSnapshot | None = None
    store: MarketFeatureStore | None = None
    decision_trace: DecisionTrace | None = None
    bookmark: Bookmark | None = None


__all__ = ["TimeTravelState"]
