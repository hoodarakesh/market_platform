"""CI grep guard: ``benchmark_lab.ground_truth_assistant`` has zero imports
from ``mie`` (any submodule) — Platform Invariant #2 / Design decision
"The Ground Truth Assistant must not use MIE. Ever."
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ASSISTANT_DIR = REPO_ROOT / "src" / "benchmark_lab" / "ground_truth_assistant"


def _imported_top_level_modules(source: str) -> set[str]:
    tree = ast.parse(source)
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module.split(".")[0])
    return modules


def test_no_mie_imports_anywhere_under_ground_truth_assistant() -> None:
    assert ASSISTANT_DIR.is_dir(), f"expected {ASSISTANT_DIR} to exist"
    offenders: dict[str, set[str]] = {}
    for path in ASSISTANT_DIR.rglob("*.py"):
        modules = _imported_top_level_modules(path.read_text())
        if "mie" in modules:
            offenders[str(path.relative_to(REPO_ROOT))] = modules
    assert not offenders, f"MIE imports found under ground_truth_assistant/: {offenders}"


def test_guard_actually_detects_a_violation(tmp_path: Path) -> None:
    """Sanity check the grep logic itself: a file that DOES import mie must
    be flagged, so this test isn't vacuously passing."""
    bad_file = tmp_path / "bad.py"
    bad_file.write_text("from mie.contracts import MarketSnapshot\n")
    modules = _imported_top_level_modules(bad_file.read_text())
    assert "mie" in modules
