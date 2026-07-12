"""M7 acceptance: ``docs/schemas/market_snapshot.schema.json`` is the current
JSON schema of ``MarketSnapshot``.

Regenerate with:

    python -c "from pathlib import Path; import json; from mie.contracts import MarketSnapshot; Path('docs/schemas/market_snapshot.schema.json').write_text(json.dumps(MarketSnapshot.model_json_schema(), indent=2, sort_keys=True) + '\\n')"

or with the ``regenerate`` helper below.
"""

from __future__ import annotations

import json
from pathlib import Path

from mie.contracts import MarketSnapshot

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "docs" / "schemas" / "market_snapshot.schema.json"


def _current_schema_text() -> str:
    return json.dumps(MarketSnapshot.model_json_schema(), indent=2, sort_keys=True) + "\n"


def test_schema_file_matches_current_model() -> None:
    assert SCHEMA_PATH.exists(), (
        f"missing schema file {SCHEMA_PATH.relative_to(REPO_ROOT)}. "
        "Run `python -m tests.tools.regen_schema` or the one-liner in the "
        "module docstring to generate it."
    )
    assert SCHEMA_PATH.read_text() == _current_schema_text(), (
        "MarketSnapshot JSON schema drifted from the published file. "
        "Regenerate docs/schemas/market_snapshot.schema.json and commit "
        "the diff alongside the model change."
    )


def regenerate() -> None:
    """Callable for CI / dev tooling — writes the current schema to the file."""
    SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_PATH.write_text(_current_schema_text())
