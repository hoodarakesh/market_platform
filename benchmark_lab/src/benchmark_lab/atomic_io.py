"""Atomic file writes — tmp-then-rename, so a process killed mid-write never
leaves a corrupt or half-written file on disk. ``os.replace`` is atomic at
the OS level; everything before it operates only on the temp file, so a
failure at any point leaves the original file (or its absence) untouched.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

import yaml


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def atomic_write_yaml(path: Path, data: dict[str, Any]) -> None:
    atomic_write_text(path, yaml.safe_dump(data, sort_keys=False, default_flow_style=False))


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def read_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text()) or {}


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())


__all__ = [
    "atomic_write_text",
    "atomic_write_yaml",
    "atomic_write_json",
    "read_yaml",
    "read_json",
]
