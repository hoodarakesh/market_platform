"""Config models + YAML loading (§9).

Invalid config MUST fail at load, not at ``evaluate()`` time. The pydantic
models below carry all validation — sums-to-one, non-negative thresholds,
allowed enum values, etc. — so a bad YAML raises ``MIEConfigError`` before any
engine call.

Every numeric threshold used by an analyzer lives here. Nothing hardcoded in
``src/mie/analyzers/``.
"""

from __future__ import annotations

import math
from datetime import time
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .contracts import AssetProfile
from .errors import MIEConfigError

_WEIGHT_TOLERANCE = 1e-6


# ---------------------------------------------------------------------------
# Section models
# ---------------------------------------------------------------------------


class ContextConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ema_bull_lookback: int = Field(gt=0)
    ema_bear_lookback: int = Field(gt=0)
    bias_min_slope_pct: float = Field(ge=0.0)


class SessionWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: time
    end: time

    @model_validator(mode="after")
    def _end_after_start(self) -> SessionWindow:
        if self.end <= self.start:
            raise ValueError("session window end must be after start")
        return self


class SessionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    orb_minutes: int = Field(gt=0)
    phases: dict[str, SessionWindow]
    expiry_weekday: str | None = None


class TrendConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adx_strong: float = Field(ge=0.0)
    adx_weak: float = Field(ge=0.0)
    slope_min_pct: float = Field(ge=0.0)

    @model_validator(mode="after")
    def _ordered(self) -> TrendConfig:
        if self.adx_strong < self.adx_weak:
            raise ValueError("adx_strong must be >= adx_weak")
        return self


class VolatilityConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    atr_low_pct: float = Field(ge=0.0)
    atr_high_pct: float = Field(ge=0.0)
    atr_explosive_pct: float = Field(ge=0.0)

    @model_validator(mode="after")
    def _ordered(self) -> VolatilityConfig:
        if not (self.atr_low_pct <= self.atr_high_pct <= self.atr_explosive_pct):
            raise ValueError("atr thresholds must be ordered low <= high <= explosive")
        return self


class StructureConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    swing_lookback: int = Field(gt=0)
    compression_range_pct: float = Field(ge=0.0)
    expansion_range_pct: float = Field(ge=0.0)


class RegimeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    breakout_confirm_bars: int = Field(gt=0)
    range_min_bars: int = Field(gt=0)
    exhaustion_rsi: float = Field(ge=0.0, le=100.0)


class TransitionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    require_previous: bool = True


class _WeightMap(BaseModel):
    """Weights that must sum to 1.0."""

    model_config = ConfigDict(extra="forbid")

    weights: dict[str, float]

    @field_validator("weights")
    @classmethod
    def _values_non_negative(cls, v: dict[str, float]) -> dict[str, float]:
        for k, val in v.items():
            if val < 0:
                raise ValueError(f"weight {k!r} is negative ({val})")
        return v

    @model_validator(mode="after")
    def _sums_to_one(self) -> _WeightMap:
        total = sum(self.weights.values())
        if not math.isclose(total, 1.0, abs_tol=_WEIGHT_TOLERANCE):
            raise ValueError(f"weights must sum to 1.0 (got {total:.6f})")
        return self


class ConfidenceConfig(_WeightMap):
    pass


class QualityConfig(_WeightMap):
    pass


class RiskLevel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position_size: str
    position_size_fraction: float = Field(ge=0.0, le=1.0)
    risk_percent: float = Field(ge=0.0)
    holding_time: str
    stop_loss_type: str
    target_type: str
    max_trades_today: int = Field(ge=0)
    allow_reentry: bool
    allow_pyramiding: bool
    cooldown_minutes: int = Field(ge=0)


class RiskConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    levels: dict[str, RiskLevel]  # keyed by regime or composite bucket

    @model_validator(mode="after")
    def _non_empty(self) -> RiskConfig:
        if not self.levels:
            raise ValueError("risk.levels must contain at least one entry")
        return self


class ScoringConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_confidence_to_trade: int = Field(ge=0, le=100)
    min_quality_to_trade: int = Field(ge=0, le=100)
    min_reasons_to_trade: int = Field(ge=0)


class WarningsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    short_series_daily: int = Field(gt=0)
    short_series_hourly: int = Field(gt=0)
    short_series_tf15: int = Field(gt=0)
    short_series_tf5: int = Field(gt=0)


# ---------------------------------------------------------------------------
# Root config
# ---------------------------------------------------------------------------


class MIEConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    context: ContextConfig
    session: SessionConfig
    trend: TrendConfig
    volatility: VolatilityConfig
    structure: StructureConfig
    regime: RegimeConfig
    transition: TransitionConfig
    confidence: ConfidenceConfig
    quality: QualityConfig
    risk: RiskConfig
    scoring: ScoringConfig
    warnings: WarningsConfig


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------


def _read_yaml(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        raise MIEConfigError(f"config file not found: {p}")
    try:
        raw = yaml.safe_load(p.read_text()) or {}
    except yaml.YAMLError as e:
        raise MIEConfigError(f"invalid YAML in {p}: {e}") from e
    if not isinstance(raw, dict):
        raise MIEConfigError(f"top-level YAML in {p} must be a mapping")
    return raw


def load_config(path: str | Path) -> MIEConfig:
    """Load and validate ``mie_default.yaml``. Raises ``MIEConfigError`` on failure."""

    raw = _read_yaml(path)
    try:
        return MIEConfig.model_validate(raw)
    except ValidationError as e:
        raise MIEConfigError(f"invalid MIE config at {path}:\n{e}") from e


def load_asset_profile(path: str | Path) -> AssetProfile:
    """Load an ``AssetProfile`` from ``config/assets/<name>.yaml``."""

    raw = _read_yaml(path)
    try:
        return AssetProfile.model_validate(raw)
    except ValidationError as e:
        raise MIEConfigError(f"invalid asset profile at {path}:\n{e}") from e


__all__ = [
    "MIEConfig",
    "ContextConfig",
    "SessionConfig",
    "SessionWindow",
    "TrendConfig",
    "VolatilityConfig",
    "StructureConfig",
    "RegimeConfig",
    "TransitionConfig",
    "ConfidenceConfig",
    "QualityConfig",
    "RiskConfig",
    "RiskLevel",
    "ScoringConfig",
    "WarningsConfig",
    "load_config",
    "load_asset_profile",
]
