"""M7 acceptance: a CONTINUOUS run over the 5 fixture sessions produces one
timeline + one knowledge artifact per tradeable session, plus a combined
summary."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from mre.config import load_config
from mre.contracts import ReplayConfig
from mre.engine import run_continuous
from mre.feature_builder import DefaultFeatureBuilder
from tests.conftest import FIXTURE_HOLIDAYS, FIXTURE_SESSION_DATES
from tests.fixtures.repository_db import NIFTY

REPO_ROOT = Path(__file__).resolve().parents[2]
MIE_CONFIG_DIR = REPO_ROOT.parent / "mie" / "config"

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


def _cfg(nifty_profile, session_date: date) -> ReplayConfig:
    return ReplayConfig(
        replay_id="replay-m7",
        session_id="m7-session",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=session_date,
    )


def test_continuous_run_over_five_fixture_sessions(
    nifty_profile, repo, builder, mie_engine, fixture_db_path, default_config_path
) -> None:
    knowledge_config = load_config(default_config_path).knowledge
    template = _cfg(nifty_profile, FIXTURE_SESSION_DATES[0])

    result = run_continuous(
        template,
        FIXTURE_SESSION_DATES,
        repo,
        builder,
        mie_engine,
        fixture_db_path,
        knowledge_config,
    )

    assert result.session_dates == FIXTURE_SESSION_DATES
    assert len(result.session_results) == len(FIXTURE_SESSION_DATES)

    tradeable_dates = [d for d in FIXTURE_SESSION_DATES if d not in FIXTURE_HOLIDAYS]
    assert len(result.knowledge) == len(tradeable_dates)
    assert {k.session_date for k in result.knowledge} == set(tradeable_dates)

    for holiday in FIXTURE_HOLIDAYS:
        idx = FIXTURE_SESSION_DATES.index(holiday)
        assert result.session_results[idx].timeline.snapshots == []
        assert result.session_results[idx].health.holiday_candles_skipped > 0

    for tradeable in tradeable_dates:
        idx = FIXTURE_SESSION_DATES.index(tradeable)
        assert result.session_results[idx].summary.total_candles == 375

    assert result.combined_summary.total_candles == 375 * len(tradeable_dates)


def test_continuous_run_respects_knowledge_enabled_false(
    nifty_profile, repo, builder, mie_engine, fixture_db_path, default_config_path
) -> None:
    knowledge_config = load_config(default_config_path).knowledge
    dates = [d for d in FIXTURE_SESSION_DATES if d not in FIXTURE_HOLIDAYS][:1]
    template = ReplayConfig(
        replay_id="replay-m7-nk",
        session_id="m7-session-nk",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=dates[0],
        knowledge_enabled=False,
    )

    result = run_continuous(
        template, dates, repo, builder, mie_engine, fixture_db_path, knowledge_config
    )

    assert result.knowledge == []
    assert len(result.session_results) == 1
