"""``BenchmarkPaths`` layout tests."""

from __future__ import annotations

from datetime import date

from benchmark_lab.dataset.paths import BenchmarkPaths, session_id_for


def test_session_id_for() -> None:
    assert session_id_for("NIFTY", date(2026, 6, 17)) == "NIFTY-2026-06-17"


def test_ensure_scaffold_creates_expected_dirs(dataset_root) -> None:
    paths = BenchmarkPaths(dataset_root)
    paths.ensure_scaffold()
    assert paths.sessions_dir.is_dir()
    assert paths.reports_dir.is_dir()
    assert paths.exports_dir.is_dir()


def test_ensure_scaffold_idempotent(dataset_root) -> None:
    paths = BenchmarkPaths(dataset_root)
    paths.ensure_scaffold()
    paths.ensure_scaffold()  # must not raise
    assert paths.sessions_dir.is_dir()


def test_session_file_paths(paths) -> None:
    sid = "NIFTY-2026-06-17"
    assert paths.metadata_file(sid).name == "metadata.yaml"
    assert paths.ground_truth_file(sid).name == "ground_truth.yaml"
    assert paths.validation_file(sid).name == "validation.yaml"
    assert paths.replay_file(sid).name == "replay.json"
    assert paths.replay_knowledge_file(sid).name == "replay_knowledge.json"
    assert paths.history_revision_file(sid, 2).name == "rev-2.yaml"
    assert paths.session_dir(sid).parent == paths.sessions_dir


def test_existing_session_ids_empty_when_no_sessions(paths) -> None:
    assert paths.existing_session_ids() == []


def test_existing_session_ids_lists_directories(paths) -> None:
    (paths.sessions_dir / "NIFTY-2026-06-17").mkdir()
    (paths.sessions_dir / "NIFTY-2026-06-18").mkdir()
    (paths.sessions_dir / "not_a_dir.txt").write_text("x")
    assert paths.existing_session_ids() == ["NIFTY-2026-06-17", "NIFTY-2026-06-18"]


def test_session_exists(paths) -> None:
    assert not paths.session_exists("NIFTY-2026-06-17")
    (paths.sessions_dir / "NIFTY-2026-06-17").mkdir()
    assert paths.session_exists("NIFTY-2026-06-17")
