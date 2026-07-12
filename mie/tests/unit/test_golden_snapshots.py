"""M7 acceptance: five fixture days → checked-in ``MarketSnapshot`` JSON.

Every fixture in ``tests/fixtures/*.yaml`` (listed explicitly in ``_CASES``)
is fed through the engine at a fixed timestamp; the resulting snapshot JSON
must byte-match ``tests/golden/<name>.json``. Regenerate the goldens with
``pytest --update-goldens`` and land the diff with a rationale (see
``tests/golden/README.md``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from mie import MarketIntelligenceEngine
from mie.contracts import MarketInputs
from tests.fixtures.builder import build_store_from_yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"
GOLDEN_DIR = REPO_ROOT / "tests" / "golden"
CONFIG = REPO_ROOT / "config"

IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class GoldenCase:
    """One row of the golden test table."""

    name: str
    timestamp: datetime


# Timestamps chosen so each fixture exercises a different SessionPhase / regime
# branch. 2026-01-07 is a Wednesday; 2026-01-08 is a Thursday (expiry).
_CASES: list[GoldenCase] = [
    GoldenCase("trend_up_day",       datetime(2026, 1, 7, 11, 15, tzinfo=IST)),
    GoldenCase("trend_down_day",     datetime(2026, 1, 7, 11, 15, tzinfo=IST)),
    GoldenCase("range_day",          datetime(2026, 1, 7, 13, 30, tzinfo=IST)),
    GoldenCase("gap_and_fail_day",   datetime(2026, 1, 7, 9, 30, tzinfo=IST)),
    GoldenCase("expiry_thursday",    datetime(2026, 1, 8, 11, 15, tzinfo=IST)),
]


@pytest.fixture(scope="module")
def engine() -> MarketIntelligenceEngine:
    return MarketIntelligenceEngine.default(
        config_path=CONFIG / "mie_default.yaml",
        asset_profile_path=CONFIG / "assets" / "nifty.yaml",
    )


@pytest.mark.parametrize("case", _CASES, ids=lambda c: c.name)
def test_golden_snapshot(
    case: GoldenCase,
    engine: MarketIntelligenceEngine,
    nifty_profile,
    update_goldens: bool,
) -> None:
    store = build_store_from_yaml(FIXTURES_DIR / f"{case.name}.yaml")
    inputs = MarketInputs(
        snapshot_id=f"snap-{case.name}",
        sequence=0,
        session_id=f"golden-{case.name}",
        timestamp=case.timestamp,
        asset=nifty_profile,
        store=store,
        previous_snapshot=None,
    )
    snapshot = engine.evaluate(inputs)
    # Pretty JSON so review diffs stay readable; trailing newline for POSIX.
    payload = json.dumps(json.loads(snapshot.model_dump_json()), indent=2, sort_keys=True) + "\n"

    golden = GOLDEN_DIR / f"{case.name}.json"
    if update_goldens:
        GOLDEN_DIR.mkdir(exist_ok=True)
        golden.write_text(payload)
        return

    assert golden.exists(), (
        f"missing golden file {golden.relative_to(REPO_ROOT)}; "
        "run `pytest --update-goldens` to generate it and commit the result."
    )
    stored = golden.read_text()
    assert stored == payload, (
        f"{case.name}: MarketSnapshot JSON drifted from golden. "
        "If this change is intentional, rerun with --update-goldens and "
        "commit the new golden alongside a rationale."
    )


def test_golden_case_list_covers_five_scenarios() -> None:
    """Spec §M7 requires ≥ 5 diverse fixture days."""
    assert len(_CASES) >= 5


def test_every_case_has_a_yaml_fixture() -> None:
    for case in _CASES:
        assert (FIXTURES_DIR / f"{case.name}.yaml").exists(), case.name
