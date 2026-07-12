"""M8 acceptance: A/B on the same session with a mutated MIE config produces
expected divergence points (§22 M8).

MIE degrades to UNKNOWN/confidence=0 whenever ``daily.close`` has fewer than
``short_series_daily`` (default 210) bars of history (see
``mie/validation.py``) — both runs would hit that guard identically over
the shared 5-day fixture DB and produce zero divergence *by construction*,
regardless of what MIE config is mutated. Uses the shared
``long_history_db_path``/``long_history_repo`` fixtures (``conftest.py``,
``tests/fixtures/long_history.py``) so the test date clears that guard and
the mutated trend thresholds actually get to influence classification.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

from mre.compare import ReplayComparison
from mre.contracts import ReplayConfig
from mre.engine import ReplayEngine
from mre.feature_builder import DefaultFeatureBuilder
from tests.fixtures.long_history import TEST_DATE
from tests.fixtures.repository_db import IST, NIFTY

REPO_ROOT = Path(__file__).resolve().parents[2]
MIE_CONFIG_DIR = REPO_ROOT.parent / "mie" / "config"

pytestmark = pytest.mark.skipif(
    not (MIE_CONFIG_DIR / "mie_default.yaml").exists(),
    reason="sibling mie checkout not found; skipping live MIE integration",
)


@pytest.fixture
def builder(nifty_profile) -> DefaultFeatureBuilder:
    return DefaultFeatureBuilder(
        session_open=nifty_profile.session_open, session_close=nifty_profile.session_close
    )


def _mie_engine(config_path: Path):
    from mie import MarketIntelligenceEngine

    return MarketIntelligenceEngine.default(
        config_path=config_path,
        asset_profile_path=MIE_CONFIG_DIR / "assets" / "nifty.yaml",
        # ``default()`` otherwise looks for strategies.yaml next to
        # config_path, which doesn't exist for the mutated tmp_path copy.
        strategies_path=MIE_CONFIG_DIR / "strategies.yaml",
    )


def _mutated_mie_config(tmp_path: Path) -> Path:
    """A copy of ``mie_default.yaml`` with the ADX trend-strength thresholds
    pushed out of reach (ADX is bounded [0, 100]) so every candle classifies
    as WEAK/SIDEWAYS regardless of what the baseline's thresholds produce —
    a direction-agnostic mutation guaranteed to diverge from the baseline
    rather than gambling on which way the fixture data's ADX happens to lean.
    """
    raw = yaml.safe_load((MIE_CONFIG_DIR / "mie_default.yaml").read_text())
    raw["trend"]["adx_strong"] = 999.0
    raw["trend"]["adx_weak"] = 998.0
    mutated = tmp_path / "mie_mutated.yaml"
    mutated.write_text(yaml.safe_dump(raw))
    return mutated


def _cfg(nifty_profile, replay_id: str) -> ReplayConfig:
    return ReplayConfig(
        replay_id=replay_id,
        session_id=f"{replay_id}-session",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=TEST_DATE,
    )


def test_ab_comparison_with_mutated_mie_config_produces_divergence(
    nifty_profile, long_history_repo, builder, long_history_db_path, tmp_path
) -> None:
    baseline_engine = ReplayEngine(
        config=_cfg(nifty_profile, "replay-baseline"),
        repository=long_history_repo,
        feature_builder=builder,
        mie_engine=_mie_engine(MIE_CONFIG_DIR / "mie_default.yaml"),
        database_path=long_history_db_path,
    )
    variant_engine = ReplayEngine(
        config=_cfg(nifty_profile, "replay-variant"),
        repository=long_history_repo,
        feature_builder=builder,
        mie_engine=_mie_engine(_mutated_mie_config(tmp_path)),
        database_path=long_history_db_path,
    )

    baseline_result = baseline_engine.run_full_session()
    variant_result = variant_engine.run_full_session()

    # Sanity: the fixture's long daily backfill actually cleared MIE's
    # degradation guard -- otherwise this test would pass vacuously (every
    # snapshot UNKNOWN/confidence=0 on both sides, no config sensitivity).
    assert baseline_result.health.degraded_snapshots < baseline_result.summary.total_candles

    cmp = ReplayComparison(baseline_result, variant_result)

    assert cmp.alignment() == "same_session"
    points = cmp.divergence_points()
    assert len(points) > 0, "mutated trend thresholds should shift at least some candles"

    summary = cmp.summary()
    assert summary.divergence_point_count == len(points)
    assert summary.total_candles_compared == 375

    # Sanity: this isn't vacuous -- baseline vs itself over the same session
    # must be exactly zero divergence, unlike baseline vs the mutated variant.
    assert ReplayComparison(baseline_result, baseline_result).divergence_points() == []


def test_ab_comparison_exports_are_consistent_with_metrics(
    nifty_profile, long_history_repo, builder, long_history_db_path, tmp_path
) -> None:
    start = datetime.combine(TEST_DATE, nifty_profile.session_open, tzinfo=IST)
    end = start + timedelta(minutes=30)

    baseline_engine = ReplayEngine(
        config=_cfg(nifty_profile, "replay-baseline-2"),
        repository=long_history_repo,
        feature_builder=builder,
        mie_engine=_mie_engine(MIE_CONFIG_DIR / "mie_default.yaml"),
        database_path=long_history_db_path,
    )
    variant_engine = ReplayEngine(
        config=_cfg(nifty_profile, "replay-variant-2"),
        repository=long_history_repo,
        feature_builder=builder,
        mie_engine=_mie_engine(_mutated_mie_config(tmp_path)),
        database_path=long_history_db_path,
    )
    baseline_result = baseline_engine.run_time_range(start, end)
    variant_result = variant_engine.run_time_range(start, end)

    cmp = ReplayComparison(baseline_result, variant_result)
    path = cmp.export(tmp_path / "cmp.json", fmt="json")

    payload = json.loads(path.read_text())
    assert payload["summary"]["divergence_point_count"] == len(cmp.divergence_points())
