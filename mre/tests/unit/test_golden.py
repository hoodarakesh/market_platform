"""M9 acceptance: golden fixture-session regression (§22 M9).

``tests/golden/replay_result_trend_session.json`` and
``replay_result_holiday_session.json`` are checked-in behavioral snapshots
of two fixture sessions — a normal tradeable day (long-history fixture,
real regime/confidence behavior, not degraded) and a holiday (empty
timeline). Deliberately *not* a raw ``ReplayResult`` export: only
``summary``, ``health``, and the snapshot sequence are compared, so an
unrelated change to provenance metadata (manifest hashes, engine version)
can't spuriously fail this test — only actual behavioral drift can.

Regenerate after an intentional behavior change with ``regenerate()``
below (see its docstring) and commit the diff alongside the change.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from mre.contracts import ReplayConfig, ReplayResult
from mre.engine import ReplayEngine
from mre.feature_builder import DefaultFeatureBuilder
from tests.fixtures.long_history import TEST_DATE
from tests.fixtures.repository_db import NIFTY

REPO_ROOT = Path(__file__).resolve().parents[2]
MIE_CONFIG_DIR = REPO_ROOT.parent / "mie" / "config"
GOLDEN_DIR = REPO_ROOT / "tests" / "golden"

HOLIDAY_DATE = date(2026, 1, 7)  # the shared fixture's synthetic holiday

pytestmark = pytest.mark.skipif(
    not (MIE_CONFIG_DIR / "mie_default.yaml").exists(),
    reason="sibling mie checkout not found; skipping live MIE integration",
)


@pytest.fixture
def mie_engine():
    from mie import MarketIntelligenceEngine

    return MarketIntelligenceEngine.default(
        config_path=MIE_CONFIG_DIR / "mie_default.yaml",
        asset_profile_path=MIE_CONFIG_DIR / "assets" / "nifty.yaml",
    )


@pytest.fixture
def builder(nifty_profile) -> DefaultFeatureBuilder:
    return DefaultFeatureBuilder(
        session_open=nifty_profile.session_open, session_close=nifty_profile.session_close
    )


def _golden_payload(result: ReplayResult) -> dict[str, Any]:
    return {
        "summary": json.loads(result.summary.model_dump_json()),
        "health": json.loads(result.health.model_dump_json()),
        "snapshots": [json.loads(s.model_dump_json()) for s in result.timeline.snapshots],
    }


def _assert_matches_golden(result: ReplayResult, path: Path) -> None:
    assert path.exists(), (
        f"missing golden file {path.relative_to(REPO_ROOT)}. See test_golden.py's "
        "module docstring / regenerate() to generate it."
    )
    expected = json.loads(path.read_text())
    actual = _golden_payload(result)
    assert actual == expected, (
        f"replay drifted from golden fixture {path.name}. If this is an intentional "
        "behavior change, regenerate the golden file and commit the diff."
    )


def test_golden_trend_session_matches(
    nifty_profile, long_history_repo, builder, mie_engine, long_history_db_path
) -> None:
    cfg = ReplayConfig(
        replay_id="golden-trend-session",
        session_id="golden-trend-session",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=TEST_DATE,
    )
    engine = ReplayEngine(
        config=cfg,
        repository=long_history_repo,
        feature_builder=builder,
        mie_engine=mie_engine,
        database_path=long_history_db_path,
    )
    result = engine.run_full_session()

    # Sanity: a golden fixture over a degraded-everywhere session wouldn't
    # actually exercise regime/confidence behavior.
    assert result.health.degraded_snapshots < result.summary.total_candles

    _assert_matches_golden(result, GOLDEN_DIR / "replay_result_trend_session.json")


def test_golden_holiday_session_matches(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = ReplayConfig(
        replay_id="golden-holiday-session",
        session_id="golden-holiday-session",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=HOLIDAY_DATE,
    )
    engine = ReplayEngine(
        config=cfg,
        repository=repo,
        feature_builder=builder,
        mie_engine=mie_engine,
        database_path=fixture_db_path,
    )
    result = engine.run_full_session()

    assert result.timeline.snapshots == []
    _assert_matches_golden(result, GOLDEN_DIR / "replay_result_holiday_session.json")


def regenerate() -> None:
    """Dev tooling: rebuild both golden fixtures from a fresh replay.

    Not run by pytest. Invoke after an intentional behavior change, review
    the diff, and commit it alongside the change that caused it:

        .venv/bin/python -c "from tests.unit.test_golden import regenerate; regenerate()"
    """
    import sys

    sys.path.insert(0, str(REPO_ROOT.parent / "mie" / "src"))
    from mie import MarketIntelligenceEngine
    from mie.contracts import AssetProfile

    from mre.repository import SqliteHistoricalRepository
    from tests.conftest import FIXTURE_HOLIDAYS, FIXTURE_SESSION_DATES
    from tests.fixtures.long_history import build_long_history_db
    from tests.fixtures.repository_db import build_fixture_db

    nifty_profile = AssetProfile(
        symbol="NIFTY",
        exchange="NSE",
        instrument_type="INDEX",
        lot_size=50,
        tick_size=0.05,
        currency="INR",
        session_open="09:15",
        session_close="15:30",
        pre_open_start="09:00",
        expiry_weekday="THURSDAY",
        timezone="Asia/Kolkata",
    )
    mie_engine = MarketIntelligenceEngine.default(
        config_path=MIE_CONFIG_DIR / "mie_default.yaml",
        asset_profile_path=MIE_CONFIG_DIR / "assets" / "nifty.yaml",
    )
    builder = DefaultFeatureBuilder(
        session_open=nifty_profile.session_open, session_close=nifty_profile.session_close
    )
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)

    long_db = REPO_ROOT / ".golden_tmp_long_history.db"
    build_long_history_db(long_db)
    long_repo = SqliteHistoricalRepository(long_db)
    trend_engine = ReplayEngine(
        config=ReplayConfig(
            replay_id="golden-trend-session",
            session_id="golden-trend-session",
            instrument=NIFTY,
            asset_profile=nifty_profile,
            session_date=TEST_DATE,
        ),
        repository=long_repo,
        feature_builder=builder,
        mie_engine=mie_engine,
        database_path=long_db,
    )
    trend_result = trend_engine.run_full_session()
    (GOLDEN_DIR / "replay_result_trend_session.json").write_text(
        json.dumps(_golden_payload(trend_result), indent=2, sort_keys=True) + "\n"
    )
    long_repo.close()
    long_db.unlink()

    std_db = REPO_ROOT / ".golden_tmp_standard.db"
    build_fixture_db(std_db, session_dates=FIXTURE_SESSION_DATES, holidays=FIXTURE_HOLIDAYS)
    std_repo = SqliteHistoricalRepository(std_db)
    holiday_engine = ReplayEngine(
        config=ReplayConfig(
            replay_id="golden-holiday-session",
            session_id="golden-holiday-session",
            instrument=NIFTY,
            asset_profile=nifty_profile,
            session_date=HOLIDAY_DATE,
        ),
        repository=std_repo,
        feature_builder=builder,
        mie_engine=mie_engine,
        database_path=std_db,
    )
    holiday_result = holiday_engine.run_full_session()
    (GOLDEN_DIR / "replay_result_holiday_session.json").write_text(
        json.dumps(_golden_payload(holiday_result), indent=2, sort_keys=True) + "\n"
    )
    std_repo.close()
    std_db.unlink()


if __name__ == "__main__":
    regenerate()
