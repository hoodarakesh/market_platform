"""Config loader tests for ``benchmark_lab_config.yaml``."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from benchmark_lab.config import BenchmarkLabConfig, load_config
from benchmark_lab.errors import BenchmarkLabConfigError

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "benchmark_lab_config.yaml"


def test_load_default_config() -> None:
    cfg = load_config(DEFAULT_CONFIG_PATH)
    assert isinstance(cfg, BenchmarkLabConfig)
    assert cfg.dataset.root == "market_benchmark"
    assert cfg.assistant.orb.opening_range_minutes == 15
    assert cfg.assistant.orb.confirmation_candles == 3
    assert cfg.assistant.trend.adx_threshold == 20.0
    assert cfg.assistant.market_type.gap_threshold_pct == 0.5
    assert cfg.assistant.difficulty.easy_adx_min == 25.0
    assert cfg.lineage.dataset_version == "1.0"


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(BenchmarkLabConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


def test_malformed_yaml_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("dataset: [broken\n")
    with pytest.raises(BenchmarkLabConfigError, match="invalid YAML"):
        load_config(bad)


def test_unknown_field_rejected(tmp_path: Path) -> None:
    raw = yaml.safe_load(DEFAULT_CONFIG_PATH.read_text())
    raw["mystery"] = {"foo": 1}
    broken = tmp_path / "extra.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(BenchmarkLabConfigError):
        load_config(broken)


def test_negative_threshold_rejected(tmp_path: Path) -> None:
    raw = yaml.safe_load(DEFAULT_CONFIG_PATH.read_text())
    raw["assistant"]["trend"]["adx_threshold"] = -5.0
    broken = tmp_path / "neg.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(BenchmarkLabConfigError):
        load_config(broken)
