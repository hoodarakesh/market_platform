"""M5 acceptance: ``build_health_report`` populates correctly, and a leaky
fake builder produces a non-zero violation count that fails the replay."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from mie.contracts import MarketRegime

from mre.context import ReplayContext
from mre.contracts import ReplayConfig, ReplayTimeline
from mre.errors import FrozenNamespaceViolationError, PointInTimeViolationError
from mre.report.health import build_health_report
from tests.fixtures.repository_db import IST, NIFTY

REPO_ROOT = Path(__file__).resolve().parents[2]
MIE_CONFIG_DIR = REPO_ROOT.parent / "mie" / "config"


def _ctx() -> ReplayContext:
    return ReplayContext(replay_id="r", session_id="s", instrument="fixture")


# ---------------------------------------------------------------------------
# Soft signals
# ---------------------------------------------------------------------------


def test_clean_run_scores_100(make_snapshot) -> None:
    ctx = _ctx()
    snapshots = [make_snapshot(timestamp=datetime(2026, 1, 8, 10, i, tzinfo=timezone.utc)) for i in range(3)]
    timeline = ReplayTimeline(session_id="s", instrument="fixture", snapshots=snapshots)
    report = build_health_report(ctx, timeline)

    assert report.point_in_time_violations == 0
    assert report.frozen_namespace_violations == 0
    assert report.future_leakage_incidents == []
    assert report.missing_candles == 0
    assert report.bad_rows == 0
    assert report.replay_health_score == 100


def test_degraded_snapshots_counted(make_snapshot) -> None:
    ctx = _ctx()
    snapshots = [
        make_snapshot(
            timestamp=datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc),
            market_regime=MarketRegime.UNKNOWN,
            trade_allowed=False,
            confidence=0,
            market_quality=0,
        ),
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc)),  # healthy
    ]
    timeline = ReplayTimeline(session_id="s", instrument="fixture", snapshots=snapshots)
    report = build_health_report(ctx, timeline)

    assert report.degraded_snapshots == 1
    assert report.unknown_regime_candles == 1


def test_no_trade_regime_counted(make_snapshot) -> None:
    ctx = _ctx()
    snapshots = [
        make_snapshot(
            timestamp=datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc),
            market_regime=MarketRegime.NO_TRADE,
            trade_allowed=False,
        ),
    ]
    timeline = ReplayTimeline(session_id="s", instrument="fixture", snapshots=snapshots)
    report = build_health_report(ctx, timeline)
    assert report.no_trade_candles == 1


def test_missing_candles_and_bad_rows_from_counters(make_snapshot) -> None:
    ctx = _ctx()
    ctx.metadata["_health_counters"] = {"missing_candle": 3, "bad_row": 2}
    timeline = ReplayTimeline(
        session_id="s", instrument="fixture", snapshots=[make_snapshot()]
    )
    report = build_health_report(ctx, timeline)

    assert report.missing_candles == 3
    assert report.bad_rows == 2
    # score = 100 - min(30,3) - min(30, 2*2) = 100 - 3 - 4 = 93
    assert report.replay_health_score == 93


def test_warnings_and_errors_bucketed_by_type() -> None:
    ctx = _ctx()
    ctx.warnings = ["bad_row: t1 high < low", "bad_row: t2 NaN close", "other: something"]
    ctx.errors = ["frozen_namespace_violation: boom"]
    timeline = ReplayTimeline(session_id="s", instrument="fixture")
    report = build_health_report(ctx, timeline)

    assert report.warnings_by_type == {"bad_row": 2, "other": 1}
    assert report.errors_by_type == {"frozen_namespace_violation": 1}


def test_hard_violation_forces_score_zero(make_snapshot) -> None:
    ctx = _ctx()
    ctx.metadata["_health_counters"] = {"point_in_time_violation": 1}
    timeline = ReplayTimeline(session_id="s", instrument="fixture", snapshots=[make_snapshot()])
    report = build_health_report(ctx, timeline)
    assert report.replay_health_score == 0


def test_leakage_incidents_force_score_zero() -> None:
    ctx = _ctx()
    ctx.metadata["_leakage_incidents"] = ["row at T+1 min visible at as_of=T"]
    timeline = ReplayTimeline(session_id="s", instrument="fixture")
    report = build_health_report(ctx, timeline)
    assert report.future_leakage_incidents == ["row at T+1 min visible at as_of=T"]
    assert report.replay_health_score == 0


def test_missing_features_surfaced_when_present() -> None:
    ctx = _ctx()
    ctx.metadata["_missing_features"] = {"hourly.rsi": 5}
    timeline = ReplayTimeline(session_id="s", instrument="fixture")
    report = build_health_report(ctx, timeline)
    assert report.missing_features == {"hourly.rsi": 5}


# ---------------------------------------------------------------------------
# Violation injection via a leaky fake builder — the spec's own test pattern
# ("point-in-time violation injection (a leaky fake builder) produces a
# non-zero violation count and fails replay").
# ---------------------------------------------------------------------------


class _LeakyBuilder:
    """Stands in for ``DefaultFeatureBuilder`` and always raises the named
    violation on the first call, simulating a Feature Builder that detected
    (or itself committed) a leak/namespace bug."""

    def __init__(self, violation: type[Exception]) -> None:
        self._violation = violation

    def build(self, instrument, as_of, source, external_instrument=None):
        raise self._violation(f"simulated violation while building {instrument} @ {as_of}")


@pytest.mark.skipif(
    not (MIE_CONFIG_DIR / "mie_default.yaml").exists(),
    reason="sibling mie checkout not found; skipping live MIE integration",
)
@pytest.mark.parametrize(
    "violation_cls, counter_key",
    [
        (PointInTimeViolationError, "point_in_time_violations"),
        (FrozenNamespaceViolationError, "frozen_namespace_violations"),
    ],
)
def test_leaky_builder_produces_nonzero_violation_and_stops_replay(
    repo, nifty_profile, violation_cls, counter_key
) -> None:
    from mie import MarketIntelligenceEngine


    mie_engine = MarketIntelligenceEngine.default(
        config_path=MIE_CONFIG_DIR / "mie_default.yaml",
        asset_profile_path=MIE_CONFIG_DIR / "assets" / "nifty.yaml",
    )
    leaky_builder = _LeakyBuilder(violation_cls)
    cfg = ReplayConfig(
        replay_id="r",
        session_id="leaky-session",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=datetime(2026, 1, 8, tzinfo=IST).date(),
    )

    engine = _make_engine(cfg, repo, leaky_builder, mie_engine)
    start = datetime(2026, 1, 8, 9, 15, tzinfo=IST)
    end = start + timedelta(minutes=5)
    result = engine.run_time_range(start, end)

    assert getattr(result.health, counter_key) >= 1
    assert result.health.replay_health_score == 0
    assert engine.is_stopped


def _make_engine(cfg, repo, builder, mie_engine):
    from mre.engine import ReplayEngine

    return ReplayEngine(
        config=cfg,
        repository=repo,
        feature_builder=builder,
        mie_engine=mie_engine,
        database_path=repo._db_path,  # noqa: SLF001 - test-only introspection
    )
