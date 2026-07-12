"""M0 acceptance: the wall-clock guard fails CI if any file in ``src/mre/``
outside ``clock.py`` calls ``datetime.now``, ``datetime.utcnow``,
``time.time``, or ``time.monotonic`` (or their variants).

Determinism is the prime directive. This test is the enforcement mechanism
for CLAUDE.md hard rule #1.

Note on ``re`` patterns: we match method-call syntax (e.g. ``datetime.now(``)
not bare token references, so a comment mentioning "datetime.now" doesn't
trip the guard, and neither does an import of the ``datetime`` class itself.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src" / "mre"
CLOCK_MODULE = SRC_DIR / "clock.py"

# Patterns that indicate a non-deterministic time source. Method-call form so
# comments/docstrings don't cause false positives.
FORBIDDEN_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bdatetime\.now\("),
    re.compile(r"\bdatetime\.utcnow\("),
    re.compile(r"\btime\.time\("),
    re.compile(r"\btime\.monotonic\("),
    re.compile(r"\btime\.monotonic_ns\("),
    re.compile(r"\btime\.perf_counter\("),
    re.compile(r"\btime\.perf_counter_ns\("),
    re.compile(r"\btime\.process_time\("),
]


def _guarded_files() -> list[Path]:
    """All ``.py`` files under ``src/mre/`` except the clock module itself."""
    return sorted(p for p in SRC_DIR.rglob("*.py") if p != CLOCK_MODULE)


@pytest.mark.parametrize(
    "module_path",
    _guarded_files(),
    ids=lambda p: str(p.relative_to(SRC_DIR)),
)
def test_module_has_no_wall_clock_reads(module_path: Path) -> None:
    text = module_path.read_text()
    offenders: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        # Strip out mre-allow-wall-clock exemption lines so a caller can opt-out with a
        # documented reason. This is not intended for pipeline code — only
        # for infrastructure that itself needs to be a boundary (there is
        # none in v1).
        if "# mre-allow-wall-clock" in line:
            continue
        for pattern in FORBIDDEN_PATTERNS:
            if pattern.search(line):
                offenders.append((lineno, line.rstrip()))
    assert not offenders, (
        f"{module_path.name} reads a wall-clock source outside clock.py:\n"
        + "\n".join(f"  line {ln}: {snippet}" for ln, snippet in offenders)
        + "\nRoute all time reads through ReplayClock (see clock.py)."
    )


def test_clock_module_exists_and_is_the_sole_exception() -> None:
    """The guard's whole premise is that ``clock.py`` is the only escape hatch."""
    assert CLOCK_MODULE.exists(), f"expected {CLOCK_MODULE.relative_to(REPO_ROOT)} to exist"
    text = CLOCK_MODULE.read_text()
    # At least one of the forbidden patterns MUST appear here — otherwise
    # clock.py isn't actually reading the wall clock, and the exemption is
    # misleading.
    assert any(p.search(text) for p in FORBIDDEN_PATTERNS), (
        "clock.py is expected to contain the wall-clock reads it exempts. "
        "If you removed them, remove the exemption too."
    )
