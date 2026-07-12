"""Pydantic-validated strategy profiles + YAML loader.

Rule ``require`` expressions are parsed and safety-checked at load time. A
malformed or unsafe expression raises ``MIEConfigError`` before any engine
call — matching the spec's rule that invalid config fails at load, not at
``evaluate()``.

Enum-keyed weight tables (``regimes``, ``volatility``, ``trend``, ``sessions``)
are validated against the corresponding contract enums so a typo like
``TREND_UPP: 1.0`` blows up loudly rather than silently scoring zero.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..contracts import Direction, MarketRegime, SessionPhase, TrendStrength, Volatility
from ..errors import MIEConfigError, UnsafeExpressionError
from .expr import extract_store_keys, parse_expression


class StrategyRule(BaseModel):
    """One row of a strategy's ``rules:`` list."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    id: str = Field(min_length=1)
    require: str = Field(min_length=1)
    # Populated in ``_compile`` — never comes from YAML.
    tree: ast.Expression | None = None
    # Populated in ``_compile`` — sorted list of store keys the rule reads.
    store_keys: list[str] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _id_no_whitespace(cls, v: str) -> str:
        if v.strip() != v or not v:
            raise ValueError("rule id must be a non-empty, unpadded string")
        return v


class StrategyProfile(BaseModel):
    """One strategy configuration entry."""

    model_config = ConfigDict(extra="forbid")

    directions: list[Direction] = Field(min_length=1)
    regimes: dict[MarketRegime, float]
    volatility: dict[Volatility, float]
    trend: dict[TrendStrength, float]
    sessions: dict[SessionPhase, float]
    min_confidence: int = Field(ge=0, le=100)
    min_quality: int = Field(ge=0, le=100)
    rules: list[StrategyRule] = Field(min_length=1)

    @field_validator("regimes", "volatility", "trend", "sessions")
    @classmethod
    def _weights_in_unit_interval(cls, v: dict) -> dict:
        for key, weight in v.items():
            if not (0.0 <= weight <= 1.0):
                raise ValueError(f"weight {key!r}={weight} must lie in [0, 1]")
        return v


class StrategiesConfig(BaseModel):
    """Top-level ``strategies.yaml`` shape."""

    model_config = ConfigDict(extra="forbid")

    strategies: dict[str, StrategyProfile] = Field(default_factory=dict)

    @field_validator("strategies")
    @classmethod
    def _names_look_like_identifiers(cls, v: dict[str, StrategyProfile]) -> dict[str, StrategyProfile]:
        for name in v:
            if not name or name != name.strip():
                raise ValueError(f"strategy name {name!r} must be non-empty and unpadded")
        return v

    @model_validator(mode="after")
    def _compile_rule_expressions(self) -> StrategiesConfig:
        for strat_name, profile in self.strategies.items():
            for rule in profile.rules:
                try:
                    rule.tree = parse_expression(rule.require)
                except UnsafeExpressionError as e:
                    raise ValueError(
                        f"strategy {strat_name!r} rule {rule.id!r}: {e}"
                    ) from e
                # Precompute the store keys this rule consults so the M1
                # trace tooling can report ``features_read`` without
                # instrumenting the safe evaluator.
                rule.store_keys = extract_store_keys(rule.tree)
        return self


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------


def load_strategies(path: str | Path) -> StrategiesConfig:
    """Load and validate ``strategies.yaml``. Empty file → no strategies."""
    p = Path(path)
    if not p.exists():
        raise MIEConfigError(f"strategies file not found: {p}")
    try:
        raw: Any = yaml.safe_load(p.read_text()) or {}
    except yaml.YAMLError as e:
        raise MIEConfigError(f"invalid YAML in {p}: {e}") from e
    if not isinstance(raw, dict):
        raise MIEConfigError(f"top-level YAML in {p} must be a mapping")
    try:
        return StrategiesConfig.model_validate(raw)
    except ValidationError as e:
        raise MIEConfigError(f"invalid strategies config at {p}:\n{e}") from e


__all__ = [
    "StrategiesConfig",
    "StrategyProfile",
    "StrategyRule",
    "load_strategies",
]
