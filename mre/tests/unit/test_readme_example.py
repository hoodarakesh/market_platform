"""M9 acceptance: the README's end-to-end example runs as written (§22 M9).

Extracts the fenced ```python block under "## End-to-end example" and
``exec()``s it verbatim — if the README's code drifts from the real API (a
renamed method, a changed import), this test fails instead of a reader
discovering it by copy-pasting a broken snippet.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
MIE_CONFIG_DIR = REPO_ROOT.parent / "mie" / "config"
README_PATH = REPO_ROOT / "README.md"

pytestmark = pytest.mark.skipif(
    not (MIE_CONFIG_DIR / "mie_default.yaml").exists(),
    reason="sibling mie checkout not found; skipping live MIE integration",
)


def _extract_example() -> str:
    text = README_PATH.read_text()
    match = re.search(r"## End-to-end example.*?```python\n(.*?)```", text, flags=re.DOTALL)
    assert match, "could not find the '## End-to-end example' code block in README.md"
    return match.group(1)


def test_readme_example_runs_as_written(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(REPO_ROOT)
    code = _extract_example()
    exec(compile(code, str(README_PATH), "exec"), {"__name__": "__main__"})
