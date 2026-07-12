"""M0 acceptance: config loader parses ``mre_default.yaml`` and rejects bad input."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from mre import MREConfigError, load_config
from mre.config import MREConfig


def test_load_default_config(default_config_path: Path) -> None:
    cfg = load_config(default_config_path)
    assert isinstance(cfg, MREConfig)
    assert cfg.diff.material_change_relative_pct == 1.0
    assert cfg.diff.material_change_absolute == 0.5
    assert [r.session_class for r in cfg.knowledge.session_classes] == [
        "EVENT_DAY",
        "TREND_UP_DAY",
        "TREND_DOWN_DAY",
        "VOLATILE_DAY",
        "RANGE_DAY",
    ]
    assert cfg.knowledge.default_session_class == "MIXED_DAY"
    assert cfg.warnings.max_missing_candles == 5
    assert cfg.bookmarks.max_per_replay == 64
    assert cfg.compare.regime_change_weight == 40.0
    assert cfg.compare.confidence_delta_weight == 1.0


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(MREConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


def test_malformed_yaml_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("diff: [broken\n")
    with pytest.raises(MREConfigError, match="invalid YAML"):
        load_config(bad)


def test_non_mapping_root_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "list.yaml"
    bad.write_text("- 1\n- 2\n")
    with pytest.raises(MREConfigError, match="mapping"):
        load_config(bad)


def test_extra_key_at_root_rejected(default_config_path: Path, tmp_path: Path) -> None:
    raw = yaml.safe_load(default_config_path.read_text())
    raw["mystery_section"] = {"foo": 1}
    broken = tmp_path / "extra.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(MREConfigError):
        load_config(broken)


def test_negative_diff_threshold_rejected(
    default_config_path: Path, tmp_path: Path
) -> None:
    raw = yaml.safe_load(default_config_path.read_text())
    raw["diff"]["material_change_relative_pct"] = -0.5
    broken = tmp_path / "neg.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(MREConfigError):
        load_config(broken)


def test_zero_bookmarks_rejected(default_config_path: Path, tmp_path: Path) -> None:
    raw = yaml.safe_load(default_config_path.read_text())
    raw["bookmarks"]["max_per_replay"] = 0
    broken = tmp_path / "zero.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(MREConfigError):
        load_config(broken)


def test_negative_compare_weight_rejected(default_config_path: Path, tmp_path: Path) -> None:
    raw = yaml.safe_load(default_config_path.read_text())
    raw["compare"]["regime_change_weight"] = -1.0
    broken = tmp_path / "neg_compare.yaml"
    broken.write_text(yaml.safe_dump(raw))
    with pytest.raises(MREConfigError):
        load_config(broken)
