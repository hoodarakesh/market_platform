"""M7 acceptance: the README quickstart runs as written.

Executes ``examples/quickstart.py`` end-to-end and asserts it produces the
documented lines on stdout. Editing either the example or the README
requires updating this test to match.
"""

from __future__ import annotations

import runpy
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = REPO_ROOT / "examples" / "quickstart.py"


def test_quickstart_runs_and_prints_expected_fields(capsys) -> None:
    # ``run_path`` executes the file as if it were the main module but returns
    # a namespace rather than exiting; we invoke ``run()`` directly.
    ns = runpy.run_path(str(EXAMPLE))
    ns["run"]()

    captured = capsys.readouterr()
    for expected in (
        "regime          =",
        "session_phase   =",
        "trade_allowed   =",
        "confidence      =",
        "market_quality  =",
        "top strategies  =",
    ):
        assert expected in captured.out, f"missing {expected!r} in quickstart stdout"
