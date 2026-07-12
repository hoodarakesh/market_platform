"""``FeatureBuilder`` Protocol + a locally-defined candle source seam.

CLAUDE.md rule #5 restricts ``feature_builder/`` imports to stdlib, numpy,
pandas, and ``mie.feature_store`` — explicitly **not** any other MRE
subpackage, including ``mre.repository``. To stay compliant while still
being callable with the real ``SqliteHistoricalRepository``, this module
defines its own minimal, duck-typed ``CandleSource`` Protocol instead of
importing the repository's ``Timeframe`` enum or ``Candle`` model. Any
object with matching methods — the real repository, a test double, a future
Parquet-backed reader — satisfies it without a shared base class.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Protocol, runtime_checkable

SourceTimeframe = Literal["MINUTE_1", "DAILY"]


@runtime_checkable
class RawCandle(Protocol):
    """Structural shape a candle-like object must expose."""

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int
    open_interest: int


@runtime_checkable
class CandleSource(Protocol):
    """Everything the Feature Builder needs from an upstream candle store.

    Matches ``mre.repository.HistoricalDataRepository`` structurally —
    ``SqliteHistoricalRepository`` satisfies this without either module
    importing the other.
    """

    def get_candles(
        self,
        instrument: str,
        timeframe: SourceTimeframe,
        as_of: datetime,
        lookback: int,
    ) -> list[RawCandle]: ...

    def trading_days(self, instrument: str, start: date, end: date) -> list[date]: ...


@runtime_checkable
class FeatureBuilder(Protocol):
    """Builds a frozen ``MarketFeatureStore`` for one candle (§6)."""

    def build(
        self,
        instrument: str,
        as_of: datetime,
        source: CandleSource,
    ): ...


__all__ = ["FeatureBuilder", "CandleSource", "RawCandle", "SourceTimeframe"]
