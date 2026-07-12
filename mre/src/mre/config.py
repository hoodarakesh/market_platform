"""Config models + YAML loader for ``mre_default.yaml``.

Invalid config MUST fail at load, not at ``replay()`` time. Every numeric
threshold used anywhere in MRE lives here; nothing hardcoded in analyzer /
health / benchmark / knowledge modules.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from mie.contracts import MarketRegime, Volatility
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .contracts import SessionClass
from .errors import MREConfigError


class DiffConfig(BaseModel):
    """Thresholds for ``SnapshotDiff`` "material change" filtering (§14)."""

    model_config = ConfigDict(extra="forbid")

    material_change_relative_pct: float = Field(default=1.0, ge=0.0)
    material_change_absolute: float = Field(default=0.5, ge=0.0)


class SessionClassRule(BaseModel):
    """One declarative rule in the ``ReplayKnowledge`` classifier (§16).

    Rules are evaluated in list order; the first whose conditions all hold
    wins. At least one condition must be set — a conditionless rule would
    swallow every session ahead of it, which is always a config mistake.
    """

    model_config = ConfigDict(extra="forbid")

    session_class: str
    market_summary: str
    dominant_regime: str | None = None
    min_regime_share: float | None = Field(default=None, ge=0.0, le=1.0)
    volatility_levels: list[str] = Field(default_factory=list)
    min_volatility_share: float | None = Field(default=None, ge=0.0, le=1.0)
    min_news_event_candles: int | None = Field(default=None, ge=0)

    @field_validator("session_class")
    @classmethod
    def _valid_session_class(cls, v: str) -> str:
        try:
            SessionClass(v)
        except ValueError:
            raise ValueError(
                f"unknown session_class {v!r}; must be one of {[c.value for c in SessionClass]}"
            ) from None
        return v

    @field_validator("dominant_regime")
    @classmethod
    def _valid_dominant_regime(cls, v: str | None) -> str | None:
        if v is None:
            return v
        try:
            MarketRegime(v)
        except ValueError:
            raise ValueError(f"unknown dominant_regime {v!r}") from None
        return v

    @field_validator("volatility_levels")
    @classmethod
    def _valid_volatility_levels(cls, v: list[str]) -> list[str]:
        for level in v:
            try:
                Volatility(level)
            except ValueError:
                raise ValueError(f"unknown volatility level {level!r}") from None
        return v

    @model_validator(mode="after")
    def _has_at_least_one_condition(self) -> SessionClassRule:
        if (
            self.dominant_regime is None
            and not self.volatility_levels
            and self.min_news_event_candles is None
        ):
            raise ValueError(f"session_class rule {self.session_class!r} has no conditions")
        return self


class KnowledgeConfig(BaseModel):
    """``ReplayKnowledge`` classifier rules (§16).

    ``session_classes`` is an ordered list of ``SessionClassRule``s; the
    first match wins. ``default_session_class`` / ``default_market_summary``
    apply when nothing matches.
    """

    model_config = ConfigDict(extra="forbid")

    session_classes: list[SessionClassRule] = Field(default_factory=list)
    default_session_class: str = "MIXED_DAY"
    default_market_summary: str = "Mixed / indeterminate day"

    @field_validator("default_session_class")
    @classmethod
    def _valid_default_session_class(cls, v: str) -> str:
        try:
            SessionClass(v)
        except ValueError:
            raise ValueError(f"unknown default_session_class {v!r}") from None
        return v


class ExportsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_output_dir: str = "replay_out"


class WarningsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_missing_candles: int = Field(default=5, ge=0)
    max_bad_rows: int = Field(default=0, ge=0)


class BookmarksConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_per_replay: int = Field(default=64, gt=0)


class CompareConfig(BaseModel):
    """Severity weights for ``ReplayComparison.divergence_points()`` (§15).

    A ``SnapshotDiff``'s severity is a weighted sum: a fixed weight per
    categorical field that changed (regime, bias, structure, trend strength,
    transition, trade_allowed), a per-point weight for confidence/quality
    deltas, and a per-item weight for material feature changes and
    reason/warning churn.
    """

    model_config = ConfigDict(extra="forbid")

    regime_change_weight: float = Field(default=40.0, ge=0.0)
    bias_change_weight: float = Field(default=15.0, ge=0.0)
    structure_change_weight: float = Field(default=15.0, ge=0.0)
    trend_strength_change_weight: float = Field(default=15.0, ge=0.0)
    transition_change_weight: float = Field(default=20.0, ge=0.0)
    trade_allowed_change_weight: float = Field(default=25.0, ge=0.0)
    confidence_delta_weight: float = Field(default=1.0, ge=0.0)
    quality_delta_weight: float = Field(default=1.0, ge=0.0)
    feature_change_weight: float = Field(default=0.5, ge=0.0)
    reason_or_warning_change_weight: float = Field(default=0.5, ge=0.0)


class MREConfig(BaseModel):
    """Root MRE config."""

    model_config = ConfigDict(extra="forbid")

    diff: DiffConfig = Field(default_factory=DiffConfig)
    knowledge: KnowledgeConfig = Field(default_factory=KnowledgeConfig)
    exports: ExportsConfig = Field(default_factory=ExportsConfig)
    warnings: WarningsConfig = Field(default_factory=WarningsConfig)
    bookmarks: BookmarksConfig = Field(default_factory=BookmarksConfig)
    compare: CompareConfig = Field(default_factory=CompareConfig)


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------


def _read_yaml(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        raise MREConfigError(f"config file not found: {p}")
    try:
        raw = yaml.safe_load(p.read_text()) or {}
    except yaml.YAMLError as e:
        raise MREConfigError(f"invalid YAML in {p}: {e}") from e
    if not isinstance(raw, dict):
        raise MREConfigError(f"top-level YAML in {p} must be a mapping")
    return raw


def load_config(path: str | Path) -> MREConfig:
    """Load and validate ``mre_default.yaml``. Raises ``MREConfigError``."""
    raw = _read_yaml(path)
    try:
        return MREConfig.model_validate(raw)
    except ValidationError as e:
        raise MREConfigError(f"invalid MRE config at {path}:\n{e}") from e


__all__ = [
    "MREConfig",
    "DiffConfig",
    "KnowledgeConfig",
    "SessionClassRule",
    "ExportsConfig",
    "WarningsConfig",
    "BookmarksConfig",
    "CompareConfig",
    "load_config",
]
