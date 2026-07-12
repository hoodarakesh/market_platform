"""Atomic write tests -- verifies a killed/failed write never leaves a
corrupt or half-written file (§Acceptance: atomic writes verified)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from benchmark_lab.atomic_io import (
    atomic_write_json,
    atomic_write_text,
    atomic_write_yaml,
    read_json,
    read_yaml,
)


def test_atomic_write_text_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "f.txt"
    atomic_write_text(path, "hello")
    assert path.read_text() == "hello"


def test_atomic_write_yaml_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "f.yaml"
    atomic_write_yaml(path, {"a": 1, "b": [1, 2, 3]})
    assert read_yaml(path) == {"a": 1, "b": [1, 2, 3]}


def test_atomic_write_json_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "f.json"
    atomic_write_json(path, {"a": 1})
    assert read_json(path) == {"a": 1}


def test_atomic_write_creates_parent_dirs(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "dir" / "f.txt"
    atomic_write_text(path, "x")
    assert path.read_text() == "x"


def test_failed_write_leaves_no_partial_file(tmp_path: Path) -> None:
    path = tmp_path / "f.txt"
    with (
        patch("os.fsync", side_effect=OSError("simulated crash mid-write")),
        pytest.raises(OSError, match="simulated crash"),
    ):
        atomic_write_text(path, "should not persist")
    assert not path.exists()
    assert list(tmp_path.iterdir()) == []  # no leftover .tmp file either


def test_failed_write_does_not_corrupt_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "f.txt"
    atomic_write_text(path, "original content")
    with (
        patch("os.fsync", side_effect=OSError("simulated crash mid-write")),
        pytest.raises(OSError),
    ):
        atomic_write_text(path, "new content that should never land")
    assert path.read_text() == "original content"
    assert len(list(tmp_path.iterdir())) == 1  # only the original file remains
