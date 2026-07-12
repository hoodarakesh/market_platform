"""Enums + pydantic v2 models that define MIE's public contract.

Everything the engine returns, and everything callers must pass in, lives here.
Models used as outputs are ``frozen`` so downstream code cannot mutate a
snapshot after it leaves ``evaluate()``.
"""

from __future__ import annotations

from datetime import datetime, time
from enum import Enum
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

if TYPE_CHECKING:
    from .feature_store.protocol import MarketFeatureStore


# ---------------------------------------------------------------------------
# Enums (§6)
# ---------------------------------------------------------------------------


class MarketBias(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class SessionPhase(str, Enum):
    PRE_OPEN = "PRE_OPEN"
    OPENING = "OPENING"
    DISCOVERY = "DISCOVERY"
    TREND_HOURS = "TREND_HOURS"
    MIDDAY = "MIDDAY"
    POWER_HOUR = "POWER_HOUR"
    CLOSING = "CLOSING"
    POST_CLOSE = "POST_CLOSE"
    EXPIRY = "EXPIRY"
    EVENT = "EVENT"


class TrendStrength(str, Enum):
    STRONG = "STRONG"
    WEAK = "WEAK"
    SIDEWAYS = "SIDEWAYS"


class Volatility(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    EXPLOSIVE = "EXPLOSIVE"


class MarketStructure(str, Enum):
    HH_HL = "HH_HL"
    LH_LL = "LH_LL"
    COMPRESSION = "COMPRESSION"
    EXPANSION = "EXPANSION"
    PULLBACK = "PULLBACK"
    DISTRIBUTION = "DISTRIBUTION"
    ACCUMULATION = "ACCUMULATION"
    MIXED = "MIXED"


class MarketRegime(str, Enum):
    UNKNOWN = "UNKNOWN"
    NO_TRADE = "NO_TRADE"
    RANGE = "RANGE"
    ACCUMULATION = "ACCUMULATION"
    BREAKOUT_UP = "BREAKOUT_UP"
    BREAKOUT_DOWN = "BREAKOUT_DOWN"
    TREND_UP = "TREND_UP"
    TREND_DOWN = "TREND_DOWN"
    TREND_EXHAUSTION = "TREND_EXHAUSTION"
    REVERSAL = "REVERSAL"
    NEWS_EVENT = "NEWS_EVENT"


class RegimeTransition(str, Enum):
    NONE = "NONE"
    RANGE_TO_BREAKOUT = "RANGE_TO_BREAKOUT"
    BREAKOUT_TO_TREND = "BREAKOUT_TO_TREND"
    TREND_TO_EXHAUSTION = "TREND_TO_EXHAUSTION"
    TREND_TO_REVERSAL = "TREND_TO_REVERSAL"
    REVERSAL_TO_TREND = "REVERSAL_TO_TREND"
    TREND_TO_RANGE = "TREND_TO_RANGE"
    RANGE_TO_RANGE = "RANGE_TO_RANGE"
    UNKNOWN = "UNKNOWN"


class Direction(str, Enum):
    LONG_FAVOURABLE = "LONG_FAVOURABLE"
    SHORT_FAVOURABLE = "SHORT_FAVOURABLE"
    NONE = "NONE"


class HoldingTime(str, Enum):
    SCALP = "SCALP"
    INTRADAY = "INTRADAY"
    SWING = "SWING"
    NONE = "NONE"


class StopLossType(str, Enum):
    PREMIUM_BASED = "PREMIUM_BASED"
    STRUCTURE_BASED = "STRUCTURE_BASED"
    ATR_BASED = "ATR_BASED"
    TIME_BASED = "TIME_BASED"


class TargetType(str, Enum):
    FIXED_RR = "FIXED_RR"
    TRAILING = "TRAILING"
    STRUCTURE_BASED = "STRUCTURE_BASED"


class PositionSize(str, Enum):
    FULL = "FULL"
    THREE_QUARTER = "THREE_QUARTER"
    HALF = "HALF"
    QUARTER = "QUARTER"
    ZERO = "ZERO"


# ---------------------------------------------------------------------------
# Asset profile
# ---------------------------------------------------------------------------


class AssetProfile(BaseModel):
    """Static description of a tradable instrument.

    Loaded from ``config/assets/<name>.yaml``. Sole source of instrument-level
    constants — asset names must never appear in ``src/``.
    """

    model_config = ConfigDict(frozen=True)

    symbol: str
    exchange: str
    instrument_type: str
    lot_size: int = Field(gt=0)
    tick_size: float = Field(gt=0.0)
    currency: str = "INR"
    session_open: time
    session_close: time
    pre_open_start: time | None = None
    expiry_weekday: str | None = None  # e.g. "THURSDAY"
    timezone: str = "Asia/Kolkata"


# ---------------------------------------------------------------------------
# Engine I/O (§7, §10)
# ---------------------------------------------------------------------------


class StrategyScore(BaseModel):
    model_config = ConfigDict(frozen=True)

    strategy: str
    score: int = Field(ge=0, le=100)
    confidence: int = Field(ge=0, le=100)
    matched_rules: list[str]
    missing_rules: list[str]


class RiskRecommendation(BaseModel):
    model_config = ConfigDict(frozen=True)

    position_size: PositionSize
    position_size_fraction: float = Field(ge=0.0, le=1.0)
    risk_percent: float = Field(ge=0.0)
    holding_time: HoldingTime
    stop_loss_type: StopLossType
    target_type: TargetType
    max_trades_today: int = Field(ge=0)
    allow_reentry: bool
    allow_pyramiding: bool
    cooldown_minutes: int = Field(ge=0)


class MarketSnapshot(BaseModel):
    """Frozen result of a single ``evaluate()`` call. Serializable to JSON."""

    model_config = ConfigDict(frozen=True)

    snapshot_id: str
    sequence: int = Field(ge=0)
    session_id: str
    schema_version: str = "4.0"
    timestamp: datetime
    asset: AssetProfile

    market_bias: MarketBias
    session_phase: SessionPhase
    market_regime: MarketRegime
    previous_regime: MarketRegime | None
    regime_transition: RegimeTransition
    trend_strength: TrendStrength
    volatility: Volatility
    market_structure: MarketStructure

    confidence: int = Field(ge=0, le=100)
    market_quality: int = Field(ge=0, le=100)

    trade_allowed: bool
    recommended_direction: Direction
    recommended_strategies: list[StrategyScore]
    risk: RiskRecommendation

    reasons: list[str]
    warnings: list[str]

    @field_validator("recommended_strategies")
    @classmethod
    def _tradeable_snapshots_have_strategies(
        cls, v: list[StrategyScore], info: Any
    ) -> list[StrategyScore]:
        # Consistency check: if trade_allowed is False, strategies must be empty.
        # (Enforced fully by the recommender; this is a belt-and-braces guard.)
        trade_allowed = info.data.get("trade_allowed")
        if trade_allowed is False and v:
            raise ValueError("recommended_strategies must be empty when trade_allowed is False")
        return v


class MarketInputs(BaseModel):
    """Everything ``evaluate()`` needs.

    The store must have its raw namespaces frozen before entry; MIE enforces
    this in ``validation.py`` and refuses to proceed otherwise.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    snapshot_id: str
    sequence: int = Field(ge=0)
    session_id: str
    timestamp: datetime
    asset: AssetProfile
    store: MarketFeatureStore
    previous_snapshot: MarketSnapshot | None = None
