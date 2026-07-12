"""Config models + YAML loader for ``benchmark_lab_config.yaml``.

Every numeric threshold the Ground Truth Assistant uses lives here —
nothing hardcoded in ``ground_truth_assistant/``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .errors import BenchmarkLabConfigError


class DatasetConfig(BaseModel):
    """Where the ``market_benchmark/`` dataset lives, relative to the
    current working directory (typically the repo root)."""

    model_config = ConfigDict(extra="forbid")

    root: str = "market_benchmark"


class OrbConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    opening_range_minutes: int = Field(default=15, gt=0)
    confirmation_window_minutes: int = Field(default=20, gt=0)
    confirmation_candles: int = Field(default=3, gt=0)


class TrendConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adx_threshold: float = Field(default=20.0, ge=0.0)


class MarketTypeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gap_threshold_pct: float = Field(default=0.5, ge=0.0)
    trend_move_threshold_pct: float = Field(default=0.5, ge=0.0)
    # instrument -> list of ISO dates with a known scheduled event (RBI
    # policy, budget day, ...). Rule 1 in the market_type ordering: a
    # config-maintained calendar, not something derivable from OHLC alone.
    event_calendar: dict[str, list[str]] = Field(default_factory=dict)


class DifficultyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    easy_adx_min: float = Field(default=25.0, ge=0.0)
    medium_adx_min: float = Field(default=15.0, ge=0.0)
    sustained_bars: int = Field(default=3, gt=0)


class AssistantConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = "1.0"
    orb: OrbConfig = Field(default_factory=OrbConfig)
    trend: TrendConfig = Field(default_factory=TrendConfig)
    market_type: MarketTypeConfig = Field(default_factory=MarketTypeConfig)
    difficulty: DifficultyConfig = Field(default_factory=DifficultyConfig)


class LineageConfig(BaseModel):
    """Dataset-level provenance. ``mre_version``/``mie_version`` are *not*
    here — they're read from the installed packages' own ``__version__`` at
    commit time (see ``curation/workflow.py``) so lineage can't drift from
    what actually produced the replay. ``dataset_version`` is a genuine
    dataset-level concept, bumped manually when publishing a new release of
    the benchmark; it drives the automatic VALIDATED -> CURATED demotion on
    reindex.
    """

    model_config = ConfigDict(extra="forbid")

    dataset_version: str = "1.0"


class ReplayResourcesConfig(BaseModel):
    """Where the CLI finds what it needs to actually run a replay: MIE's
    config + per-instrument asset profiles, and the historical database.
    Paths are relative to the current working directory (repo root)."""

    model_config = ConfigDict(extra="forbid")

    mie_config_path: str = "mie/config/mie_default.yaml"
    mie_assets_dir: str = "mie/config/assets"
    database_path: str = "/home/rakesh/trading/upstox_options_data/option_history.db"


class BenchmarkLabConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset: DatasetConfig = Field(default_factory=DatasetConfig)
    assistant: AssistantConfig = Field(default_factory=AssistantConfig)
    lineage: LineageConfig = Field(default_factory=LineageConfig)
    replay: ReplayResourcesConfig = Field(default_factory=ReplayResourcesConfig)


def _read_yaml(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        raise BenchmarkLabConfigError(f"config file not found: {p}")
    try:
        raw = yaml.safe_load(p.read_text()) or {}
    except yaml.YAMLError as e:
        raise BenchmarkLabConfigError(f"invalid YAML in {p}: {e}") from e
    if not isinstance(raw, dict):
        raise BenchmarkLabConfigError(f"top-level YAML in {p} must be a mapping")
    return raw


def load_config(path: str | Path) -> BenchmarkLabConfig:
    """Load and validate ``benchmark_lab_config.yaml``. Raises
    ``BenchmarkLabConfigError`` at load time -- never at command-run time."""
    raw = _read_yaml(path)
    try:
        return BenchmarkLabConfig.model_validate(raw)
    except ValidationError as e:
        raise BenchmarkLabConfigError(f"invalid benchmark_lab config at {path}:\n{e}") from e


__all__ = [
    "BenchmarkLabConfig",
    "DatasetConfig",
    "AssistantConfig",
    "OrbConfig",
    "TrendConfig",
    "MarketTypeConfig",
    "DifficultyConfig",
    "LineageConfig",
    "ReplayResourcesConfig",
    "load_config",
]
