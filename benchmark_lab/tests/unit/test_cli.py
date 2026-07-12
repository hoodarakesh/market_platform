"""CLI wiring tests for the browsing/status commands (list/show/stats/
validate/lock/unlock/deprecate/remove/reindex).

``add``/``add-batch``/``review`` are exercised end-to-end (with live MRE +
MIE) in ``test_workflow.py`` -- these tests seed a dataset directly via
``BenchmarkManager`` and only check the CLI's own wiring (arg parsing,
output, exit codes), so they stay fast and don't need mie/mre at all.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner
from platform_contracts.ground_truth import Difficulty, GroundTruth, MarketType

from benchmark_lab.cli import cli
from benchmark_lab.dataset.manager import BenchmarkManager

SESSION_ID = "NIFTY-2026-06-17"
INSTRUMENT = "NIFTY"
SESSION_DATE = date(2026, 6, 17)


def _reviewed_gt(**overrides) -> GroundTruth:
    base = dict(
        _status="reviewed",
        _reviewer="rakesh",
        _reviewed_at=datetime(2026, 7, 11, 10, 0),
        instrument=INSTRUMENT,
        date=SESSION_DATE,
        market_type=MarketType.TREND_UP,
        difficulty=Difficulty.EASY,
    )
    base.update(overrides)
    return GroundTruth(**base)


def _draft_gt(**overrides) -> GroundTruth:
    base = dict(
        _status="draft_needs_review",
        _assistant_version="1.0",
        instrument=INSTRUMENT,
        date=SESSION_DATE,
        market_type=MarketType.TREND_UP,
        difficulty=Difficulty.EASY,
        _reasoning={"market_type": "because"},
    )
    base.update(overrides)
    return GroundTruth(**base)


def _fake_resources(cfg, instrument):
    return (object(), object(), object(), object())


@pytest.fixture
def config_path(dataset_root: Path, tmp_path: Path) -> Path:
    cfg = {"dataset": {"root": str(dataset_root)}}
    path = tmp_path / "benchmark_lab_config.yaml"
    path.write_text(yaml.safe_dump(cfg))
    return path


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def seeded_manager(paths, fixed_clock) -> BenchmarkManager:
    manager = BenchmarkManager(paths, fixed_clock, dataset_version="1.0")
    manager.commit_reviewed(
        SESSION_ID,
        INSTRUMENT,
        SESSION_DATE,
        _reviewed_gt(),
        categories=["trend_up", "expiry"],
        added_by="rakesh",
        mre_version="1.0.0",
        mie_version="1.0.0",
        assistant_version="1.0",
    )
    paths.replay_file(SESSION_ID).write_text("{}")
    return manager


def _invoke(runner: CliRunner, config_path: Path, *args: str):
    return runner.invoke(cli, ["--config", str(config_path)] + list(args))


def test_reindex_on_empty_dataset(runner, config_path, dataset_root) -> None:
    result = _invoke(runner, config_path, "reindex")
    assert result.exit_code == 0
    assert "0 session(s)" in result.output


def test_list_shows_seeded_session(runner, config_path, seeded_manager) -> None:
    result = _invoke(runner, config_path, "list")
    assert result.exit_code == 0
    assert SESSION_ID in result.output


def test_list_filters_by_category(runner, config_path, seeded_manager) -> None:
    result = _invoke(runner, config_path, "list", "--category", "expiry")
    assert SESSION_ID in result.output

    result = _invoke(runner, config_path, "list", "--category", "range")
    assert "No matching" in result.output


def test_list_filters_by_difficulty(runner, config_path, seeded_manager) -> None:
    result = _invoke(runner, config_path, "list", "--difficulty", "EASY")
    assert SESSION_ID in result.output

    result = _invoke(runner, config_path, "list", "--difficulty", "HARD")
    assert "No matching" in result.output


def test_show_prints_session_details(runner, config_path, seeded_manager) -> None:
    result = _invoke(runner, config_path, "show", SESSION_ID)
    assert result.exit_code == 0
    assert "CURATED" in result.output
    assert "TREND_UP" in result.output


def test_show_missing_session_fails(runner, config_path, dataset_root) -> None:
    result = _invoke(runner, config_path, "show", "NOPE-2026-01-01")
    assert result.exit_code != 0


def test_stats_reports_counts(runner, config_path, seeded_manager) -> None:
    result = _invoke(runner, config_path, "stats")
    assert result.exit_code == 0
    assert "Total sessions: 1" in result.output


def test_validate_clean_dataset(runner, config_path, seeded_manager) -> None:
    result = _invoke(runner, config_path, "validate")
    assert result.exit_code == 0
    assert "OK" in result.output


def test_validate_reports_missing_files(runner, config_path, seeded_manager, paths) -> None:
    paths.validation_file(SESSION_ID).unlink()
    result = _invoke(runner, config_path, "validate")
    assert result.exit_code != 0
    assert "validation.yaml" in result.output


def test_lock_then_remove_without_unlock_fails(runner, config_path, seeded_manager) -> None:
    result = _invoke(runner, config_path, "lock", SESSION_ID)
    assert result.exit_code == 0
    assert "LOCKED" in result.output

    result = _invoke(runner, config_path, "remove", SESSION_ID, "--confirm")
    assert result.exit_code != 0


def test_lock_unlock_round_trip(runner, config_path, seeded_manager) -> None:
    _invoke(runner, config_path, "lock", SESSION_ID)
    result = _invoke(runner, config_path, "unlock", SESSION_ID, "--reason", "fixing a typo")
    assert result.exit_code == 0
    assert "CURATED" in result.output


def test_deprecate(runner, config_path, seeded_manager) -> None:
    result = _invoke(runner, config_path, "deprecate", SESSION_ID, "--reason", "superseded")
    assert result.exit_code == 0
    assert "DEPRECATED" in result.output


def test_remove_requires_confirm_flag(runner, config_path, seeded_manager) -> None:
    result = _invoke(runner, config_path, "remove", SESSION_ID)
    assert result.exit_code != 0
    assert "--confirm" in result.output


def test_remove_with_confirm(runner, config_path, seeded_manager, paths) -> None:
    result = _invoke(runner, config_path, "remove", SESSION_ID, "--confirm")
    assert result.exit_code == 0
    assert not paths.session_dir(SESSION_ID).exists()


# ---------------------------------------------------------------------------
# add / add-batch / review -- mocked resources + underlying workflow calls,
# so these exercise the CLI's own wiring (arg parsing, output, exit codes,
# error surfacing) without needing live mie/mre.
# ---------------------------------------------------------------------------


def test_add_command_reports_draft(runner, config_path, monkeypatch) -> None:
    monkeypatch.setattr("benchmark_lab.cli._build_replay_resources", _fake_resources)
    monkeypatch.setattr("benchmark_lab.cli.add_session", lambda **kwargs: _draft_gt())

    result = _invoke(runner, config_path, "add", INSTRUMENT, SESSION_DATE.isoformat())
    assert result.exit_code == 0
    assert "Draft written" in result.output


def test_add_command_reports_committed(runner, config_path, monkeypatch) -> None:
    monkeypatch.setattr("benchmark_lab.cli._build_replay_resources", _fake_resources)
    monkeypatch.setattr("benchmark_lab.cli.add_session", lambda **kwargs: _reviewed_gt())

    result = _invoke(runner, config_path, "add", INSTRUMENT, SESSION_DATE.isoformat())
    assert result.exit_code == 0
    assert "Committed" in result.output


def test_add_command_surfaces_benchmark_lab_error(runner, config_path, monkeypatch) -> None:
    from benchmark_lab.errors import SessionExistsError

    def _raise(**kwargs):
        raise SessionExistsError("already exists")

    monkeypatch.setattr("benchmark_lab.cli._build_replay_resources", _fake_resources)
    monkeypatch.setattr("benchmark_lab.cli.add_session", _raise)

    result = _invoke(runner, config_path, "add", INSTRUMENT, SESSION_DATE.isoformat())
    assert result.exit_code != 0
    assert "already exists" in result.output


def test_add_batch_command_builds_resources_once_per_instrument(
    runner, config_path, tmp_path, monkeypatch
) -> None:
    calls = []

    def counting_resources(cfg, instrument):
        calls.append(instrument)
        return _fake_resources(cfg, instrument)

    monkeypatch.setattr("benchmark_lab.cli._build_replay_resources", counting_resources)
    monkeypatch.setattr("benchmark_lab.cli.add_session", lambda **kwargs: _draft_gt())

    sessions_file = tmp_path / "sessions.yaml"
    sessions_file.write_text(
        yaml.safe_dump(
            [
                {"instrument": INSTRUMENT, "date": "2026-06-17"},
                {"instrument": INSTRUMENT, "date": "2026-06-18"},
            ]
        )
    )
    result = _invoke(runner, config_path, "add-batch", str(sessions_file))
    assert result.exit_code == 0
    assert "2 draft session(s) written." in result.output
    assert calls == [INSTRUMENT]  # built once, reused for the second session


def test_add_batch_command_skips_failures_and_continues(
    runner, config_path, tmp_path, monkeypatch
) -> None:
    from benchmark_lab.errors import SessionExistsError

    call_count = 0

    def flaky_add(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise SessionExistsError("dup")
        return _draft_gt()

    monkeypatch.setattr("benchmark_lab.cli._build_replay_resources", _fake_resources)
    monkeypatch.setattr("benchmark_lab.cli.add_session", flaky_add)

    sessions_file = tmp_path / "sessions.yaml"
    sessions_file.write_text(
        yaml.safe_dump(
            [
                {"instrument": INSTRUMENT, "date": "2026-06-17"},
                {"instrument": INSTRUMENT, "date": "2026-06-18"},
            ]
        )
    )
    result = _invoke(runner, config_path, "add-batch", str(sessions_file))
    assert result.exit_code == 0
    assert "Skipped" in result.output
    assert "1 draft session(s) written." in result.output


def test_review_command_reports_committed(runner, config_path, monkeypatch) -> None:
    monkeypatch.setattr("benchmark_lab.cli._build_replay_resources", _fake_resources)
    monkeypatch.setattr(
        "benchmark_lab.cli.review_session", lambda session_id, **kwargs: _reviewed_gt()
    )

    result = _invoke(runner, config_path, "review", SESSION_ID)
    assert result.exit_code == 0
    assert "committed" in result.output


def test_review_command_reports_still_draft(runner, config_path, monkeypatch) -> None:
    monkeypatch.setattr("benchmark_lab.cli._build_replay_resources", _fake_resources)
    monkeypatch.setattr(
        "benchmark_lab.cli.review_session", lambda session_id, **kwargs: _draft_gt()
    )

    result = _invoke(runner, config_path, "review", SESSION_ID)
    assert result.exit_code == 0
    assert "still draft_needs_review" in result.output


def test_review_command_surfaces_benchmark_lab_error(runner, config_path, monkeypatch) -> None:
    from benchmark_lab.errors import SessionNotFoundError

    def _raise(session_id, **kwargs):
        raise SessionNotFoundError("no such session")

    monkeypatch.setattr("benchmark_lab.cli._build_replay_resources", _fake_resources)
    monkeypatch.setattr("benchmark_lab.cli.review_session", _raise)

    result = _invoke(runner, config_path, "review", "NOPE-2026-01-01")
    assert result.exit_code != 0
    assert "no such session" in result.output
