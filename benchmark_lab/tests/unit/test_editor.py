"""``open_in_editor`` -- launches ``$EDITOR`` and waits."""

from __future__ import annotations

from pathlib import Path

from benchmark_lab.curation.editor import open_in_editor


def test_open_in_editor_invokes_configured_editor(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "f.yaml"
    target.write_text("x: 1\n")
    # `true` exits 0 immediately without touching the file -- exercises the
    # real subprocess.run() call path without needing an interactive editor.
    monkeypatch.setenv("EDITOR", "true")
    open_in_editor(target)  # must not raise


def test_open_in_editor_defaults_to_vi_when_editor_unset(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("EDITOR", raising=False)
    monkeypatch.setattr(
        "benchmark_lab.curation.editor.subprocess.run", lambda args, check: args
    )
    target = tmp_path / "f.yaml"
    open_in_editor(target)  # picks up the default without raising
