"""M7 acceptance: JSON/CSV/Parquet exports round-trip losslessly."""

from __future__ import annotations

from datetime import datetime, timezone

from mre.contracts import (
    MarketRegime,
    ReplayBenchmarks,
    ReplayHealthReport,
    ReplayManifest,
    ReplayResult,
    ReplaySummary,
    ReplayTimeline,
)
from mre.export import (
    export_result_json,
    export_snapshots_csv,
    export_snapshots_parquet,
    import_result_json,
    import_snapshots_csv,
    import_snapshots_parquet,
)


def _manifest() -> ReplayManifest:
    return ReplayManifest(
        replay_id="replay-export",
        created_at=datetime(2026, 1, 8, 4, 0, tzinfo=timezone.utc),
        engine_version="0.1.0",
        mie_version="0.1.0",
        feature_builder_version="0.1.0",
        config_hash="a" * 64,
        database_hash="b" * 64,
        python_version="3.10.12",
        platform="Linux",
    )


def _result(replay_config, nifty_profile, snapshots) -> ReplayResult:
    return ReplayResult(
        manifest=_manifest(),
        config=replay_config,
        summary=ReplaySummary(),
        health=ReplayHealthReport(),
        benchmarks=ReplayBenchmarks(),
        knowledge=None,
        timeline=ReplayTimeline(
            session_id="s", instrument=nifty_profile.symbol, snapshots=snapshots
        ),
    )


def test_json_export_round_trips_full_result(
    replay_config, nifty_profile, make_snapshot, tmp_path
) -> None:
    snapshots = [
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)),
        make_snapshot(
            timestamp=datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc),
            market_regime=MarketRegime.BREAKOUT_UP,
            reasons=["r1", "r2", "r3"],
            warnings=["w1"],
        ),
    ]
    result = _result(replay_config, nifty_profile, snapshots)

    path = export_result_json(result, tmp_path / "result.json")
    assert path.exists()

    assert import_result_json(path) == result


def test_csv_export_round_trips_snapshots_losslessly(
    nifty_profile, make_snapshot, tmp_path
) -> None:
    snapshots = [
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)),
        make_snapshot(
            timestamp=datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc),
            market_regime=MarketRegime.TREND_DOWN,
            confidence=12,
            reasons=["reason one", "reason, with a comma"],
            warnings=['warn "quoted" text'],
        ),
    ]
    timeline = ReplayTimeline(
        session_id="s", instrument=nifty_profile.symbol, snapshots=snapshots
    )

    path = export_snapshots_csv(timeline, tmp_path / "snapshots.csv")
    assert path.exists()

    assert import_snapshots_csv(path) == snapshots


def test_parquet_export_round_trips_snapshots_losslessly(
    nifty_profile, make_snapshot, tmp_path
) -> None:
    snapshots = [
        make_snapshot(timestamp=datetime(2026, 1, 8, 10, 0, tzinfo=timezone.utc)),
        make_snapshot(
            timestamp=datetime(2026, 1, 8, 10, 1, tzinfo=timezone.utc),
            market_regime=MarketRegime.RANGE,
            trade_allowed=False,
        ),
    ]
    timeline = ReplayTimeline(
        session_id="s", instrument=nifty_profile.symbol, snapshots=snapshots
    )

    path = export_snapshots_parquet(timeline, tmp_path / "snapshots.parquet")
    assert path.exists()

    assert import_snapshots_parquet(path) == snapshots


def test_csv_export_of_empty_timeline_round_trips_to_empty_list(nifty_profile, tmp_path) -> None:
    timeline = ReplayTimeline(session_id="s", instrument=nifty_profile.symbol, snapshots=[])
    path = export_snapshots_csv(timeline, tmp_path / "empty.csv")
    assert import_snapshots_csv(path) == []


def test_parquet_export_of_empty_timeline_round_trips_to_empty_list(
    nifty_profile, tmp_path
) -> None:
    timeline = ReplayTimeline(session_id="s", instrument=nifty_profile.symbol, snapshots=[])
    path = export_snapshots_parquet(timeline, tmp_path / "empty.parquet")
    assert import_snapshots_parquet(path) == []
