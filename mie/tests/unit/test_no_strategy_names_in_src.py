"""M5 acceptance: no strategy name appears anywhere in ``src/mie/``.

Strategy names live in ``config/strategies.yaml`` and are looked up
dynamically by the declarative recommender. Any occurrence of a seeded
strategy name inside ``src/`` is a signal that strategy-specific logic has
leaked into engine code — which the spec explicitly forbids.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src" / "mie"
STRATEGIES_YAML = REPO_ROOT / "config" / "strategies.yaml"


def _seeded_names() -> list[str]:
    raw = yaml.safe_load(STRATEGIES_YAML.read_text()) or {}
    return sorted(raw.get("strategies", {}).keys())


def _all_src_files() -> list[Path]:
    return sorted(SRC_DIR.rglob("*.py"))


@pytest.mark.parametrize("strategy_name", _seeded_names())
def test_strategy_name_absent_from_src(strategy_name: str) -> None:
    offenders: list[tuple[Path, int]] = []
    for path in _all_src_files():
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            if strategy_name in line:
                offenders.append((path.relative_to(REPO_ROOT), lineno))
    assert not offenders, (
        f"strategy name {strategy_name!r} appears in src/: {offenders}. "
        "Strategy-specific logic must stay in config/strategies.yaml."
    )
