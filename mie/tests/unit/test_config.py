"""M0 acceptance: config load succeeds on the default YAML and fails loudly otherwise."""

from __future__ import annotations

from datetime import time
from pathlib import Path

import pytest
import yaml

from mie.config import load_asset_profile, load_config
from mie.contracts import AssetProfile
from mie.errors import MIEConfigError


def test_load_default_config(default_config_path: Path) -> None:
    cfg = load_config(default_config_path)
    # weight maps sum to 1.0
    assert abs(sum(cfg.confidence.weights.values()) - 1.0) < 1e-6
    assert abs(sum(cfg.quality.weights.values()) - 1.0) < 1e-6
    # scoring thresholds match spec seeds
    assert cfg.scoring.min_confidence_to_trade == 40
    assert cfg.scoring.min_quality_to_trade == 50
    assert cfg.scoring.min_reasons_to_trade == 3
    # session phases parsed as time objects
    assert cfg.session.phases["OPENING"].start == time(9, 15)
    # risk levels present for the enums the engine will use
    assert "TREND_UP" in cfg.risk.levels
    assert cfg.risk.levels["NO_TRADE"].position_size == "ZERO"


def test_load_nifty_profile(nifty_asset_path: Path) -> None:
    profile = load_asset_profile(nifty_asset_path)
    assert isinstance(profile, AssetProfile)
    assert profile.symbol == "NIFTY"
    assert profile.lot_size == 50
    assert profile.session_open == time(9, 15)


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(MIEConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


def test_malformed_yaml_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("context: [unbalanced\n")
    with pytest.raises(MIEConfigError, match="invalid YAML"):
        load_config(bad)


def test_weights_not_summing_to_one_raises(
    default_config_path: Path, tmp_path: Path
) -> None:
    raw = yaml.safe_load(default_config_path.read_text())
    raw["confidence"]["weights"]["context"] += 0.5  # break the sum
    broken = tmp_path / "broken.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(MIEConfigError, match="weights must sum to 1.0"):
        load_config(broken)


def test_negative_weight_raises(default_config_path: Path, tmp_path: Path) -> None:
    raw = yaml.safe_load(default_config_path.read_text())
    raw["quality"]["weights"]["trend"] = -0.1
    raw["quality"]["weights"]["volatility"] = 0.30 + 0.25 + 0.1  # keep sum = 1.0
    broken = tmp_path / "neg.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(MIEConfigError, match="negative"):
        load_config(broken)


def test_extra_key_at_root_rejected(default_config_path: Path, tmp_path: Path) -> None:
    raw = yaml.safe_load(default_config_path.read_text())
    raw["mystery_section"] = {"foo": 1}
    broken = tmp_path / "extra.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(MIEConfigError):
        load_config(broken)


def test_session_window_end_before_start_rejected(
    default_config_path: Path, tmp_path: Path
) -> None:
    raw = yaml.safe_load(default_config_path.read_text())
    raw["session"]["phases"]["OPENING"] = {"start": "10:00", "end": "09:15"}
    broken = tmp_path / "backwards.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(MIEConfigError):
        load_config(broken)


def test_adx_ordering_enforced(default_config_path: Path, tmp_path: Path) -> None:
    raw = yaml.safe_load(default_config_path.read_text())
    raw["trend"]["adx_strong"] = 5.0
    raw["trend"]["adx_weak"] = 20.0
    broken = tmp_path / "adx.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(MIEConfigError, match="adx_strong"):
        load_config(broken)


def test_atr_ordering_enforced(default_config_path: Path, tmp_path: Path) -> None:
    raw = yaml.safe_load(default_config_path.read_text())
    raw["volatility"]["atr_low_pct"] = 2.0  # break the ordering
    broken = tmp_path / "atr.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(MIEConfigError, match="atr thresholds"):
        load_config(broken)
