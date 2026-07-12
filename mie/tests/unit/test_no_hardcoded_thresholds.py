"""M2 acceptance: no analyzer module hardcodes a threshold constant.

Every numeric threshold used to bucket a value must come from ``MIEConfig``.
The check walks the AST of each analyzer module and rejects float literals
that are not on a small whitelist (unit conversions like ``100.0`` for
percentage, and trivial ``0.0`` / ``1.0`` / ``-1.0``).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ANALYZER_DIR = Path(__file__).resolve().parents[2] / "src" / "mie" / "analyzers"

# Values that are unit conversions or trivial identities, not thresholds. Any
# other float literal in an analyzer module is a smell that config should own.
ALLOWED_FLOAT_LITERALS = frozenset({0.0, 1.0, -1.0, 100.0})


def _analyzer_modules() -> list[Path]:
    # Only concrete analyzer implementations. `base.py` and `__init__.py` are
    # DI wiring, not rule logic; skip them.
    skip = {"__init__.py", "base.py"}
    return sorted(p for p in ANALYZER_DIR.glob("*.py") if p.name not in skip)


@pytest.mark.parametrize("module_path", _analyzer_modules(), ids=lambda p: p.name)
def test_module_has_no_hardcoded_float_threshold(module_path: Path) -> None:
    tree = ast.parse(module_path.read_text())
    offenders: list[tuple[int, float]] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant):
            continue
        value = node.value
        if isinstance(value, bool):  # bool subclasses int; skip
            continue
        if not isinstance(value, float):
            continue
        if value in ALLOWED_FLOAT_LITERALS:
            continue
        offenders.append((node.lineno, value))

    assert not offenders, (
        f"{module_path.name} contains float literals that must come from config: "
        f"{offenders}. Whitelist is {sorted(ALLOWED_FLOAT_LITERALS)}."
    )
