"""M9 acceptance: a soft/hard performance floor on replay throughput (§13.3,
§22 M9).

The soft floor warns (never fails) — CI runner speed varies and shouldn't
flake the build. The hard floor is deliberately generous (an order of
magnitude below the soft one) so it only trips on a genuine regression
(e.g. an accidentally-quadratic loop), not routine variance.
"""

from __future__ import annotations

import warnings
from datetime import date
from pathlib import Path

import pytest

from mre.contracts import ReplayConfig
from mre.engine import ReplayEngine
from mre.feature_builder import DefaultFeatureBuilder
from tests.fixtures.repository_db import NIFTY

REPO_ROOT = Path(__file__).resolve().parents[2]
MIE_CONFIG_DIR = REPO_ROOT.parent / "mie" / "config"

pytestmark = pytest.mark.skipif(
    not (MIE_CONFIG_DIR / "mie_default.yaml").exists(),
    reason="sibling mie checkout not found; skipping live MIE integration",
)

SOFT_FLOOR_SNAPSHOTS_PER_SECOND = 5.0
HARD_FLOOR_SNAPSHOTS_PER_SECOND = 1.0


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


def test_full_session_throughput_meets_performance_floor(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = ReplayConfig(
        replay_id="perf-smoke",
        session_id="perf-smoke",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=date(2026, 1, 8),
    )
    engine = ReplayEngine(
        config=cfg,
        repository=repo,
        feature_builder=builder,
        mie_engine=mie_engine,
        database_path=fixture_db_path,
    )
    result = engine.run_full_session()

    assert result.summary.total_candles == 375
    assert result.benchmarks.wall_duration_ms > 0
    rate = result.benchmarks.snapshots_per_second

    if rate < SOFT_FLOOR_SNAPSHOTS_PER_SECOND:
        warnings.warn(
            f"replay throughput {rate:.2f} snapshots/sec is below the soft floor "
            f"({SOFT_FLOOR_SNAPSHOTS_PER_SECOND}) — not failing, but worth investigating "
            "if this persists across runs.",
            stacklevel=1,
        )

    assert rate >= HARD_FLOOR_SNAPSHOTS_PER_SECOND, (
        f"replay throughput {rate:.2f} snapshots/sec is below the hard floor "
        f"({HARD_FLOOR_SNAPSHOTS_PER_SECOND}) — likely a genuine performance regression, "
        "not routine CI-runner variance."
    )


def test_benchmarks_report_per_stage_timings(
    nifty_profile, repo, builder, mie_engine, fixture_db_path
) -> None:
    cfg = ReplayConfig(
        replay_id="perf-smoke-stages",
        session_id="perf-smoke-stages",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=date(2026, 1, 8),
    )
    engine = ReplayEngine(
        config=cfg,
        repository=repo,
        feature_builder=builder,
        mie_engine=mie_engine,
        database_path=fixture_db_path,
    )
    result = engine.run_full_session()

    stage_names = {s.stage for s in result.benchmarks.stages}
    assert {"feature_build", "mie_evaluate", "publish", "strategy"} <= stage_names
    for stage in result.benchmarks.stages:
        assert stage.calls == 375
        assert stage.p50_us <= stage.p95_us <= stage.p99_us <= stage.max_us
