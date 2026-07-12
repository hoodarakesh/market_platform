"""M3 acceptance: ``feature_builder/`` imports stay within CLAUDE.md rule #5.

Allowed: stdlib, numpy, pandas, ``mie.feature_store``, and internal relative
imports within ``feature_builder/`` itself. Forbidden: any other MRE
subpackage (``mre.engine``, ``mre.timeline``, ``mre.report``, ``mre.trace``,
``mre.repository``, etc.) and any other third-party package (e.g. pydantic).
This is what keeps ``feature_builder/`` extractable to a shared package later.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
FEATURE_BUILDER_DIR = REPO_ROOT / "src" / "mre" / "feature_builder"

_STDLIB_MODULES = set(sys.stdlib_module_names) if hasattr(sys, "stdlib_module_names") else set()

_ALLOWED_THIRD_PARTY_ROOTS = frozenset({"numpy", "pandas"})
_ALLOWED_MIE_MODULES = frozenset({"mie.feature_store"})


def _files() -> list[Path]:
    return sorted(FEATURE_BUILDER_DIR.rglob("*.py"))


def _root_module(dotted: str) -> str:
    return dotted.split(".", 1)[0]


def _check_module(module_name: str, level: int) -> str | None:
    """Return a violation message, or None if the import is allowed."""
    if level > 0:
        return None  # relative import within feature_builder/ itself — fine.
    root = _root_module(module_name)
    if root in _STDLIB_MODULES or root == "__future__":
        return None
    if root in _ALLOWED_THIRD_PARTY_ROOTS:
        return None
    if root == "mie":
        if module_name in _ALLOWED_MIE_MODULES or module_name.startswith("mie.feature_store."):
            return None
        return f"mie import {module_name!r} is not mie.feature_store"
    if root == "mre":
        return f"cross-subpackage import {module_name!r} — feature_builder/ may not import other mre subpackages"
    return f"disallowed third-party import {module_name!r}"


@pytest.mark.parametrize("path", _files(), ids=lambda p: str(p.relative_to(FEATURE_BUILDER_DIR)))
def test_feature_builder_module_imports_are_allowed(path: Path) -> None:
    tree = ast.parse(path.read_text(), filename=str(path))
    violations: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                msg = _check_module(alias.name, level=0)
                if msg:
                    violations.append(f"line {node.lineno}: {msg}")
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue  # relative import ("from . import x" / "from .foo import y")
            module_name = node.module or ""
            msg = _check_module(module_name, level=0)
            if msg:
                violations.append(f"line {node.lineno}: {msg}")

    assert not violations, (
        f"{path.relative_to(FEATURE_BUILDER_DIR)} violates the feature_builder/ "
        f"import restriction:\n" + "\n".join(violations)
    )
