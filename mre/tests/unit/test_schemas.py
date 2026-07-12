"""M9 acceptance: ``docs/schemas/*.json`` are the current JSON schemas of
``ReplayResult``, ``ReplayKnowledge``, and ``EvaluationTrace`` (§22 M9).

Regenerate after a model change with:

    .venv/bin/python -c "from tests.unit.test_schemas import regenerate; regenerate()"

and commit the diff alongside the change that caused it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mre.contracts import EvaluationTrace, ReplayKnowledge, ReplayResult

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = REPO_ROOT / "docs" / "schemas"

_MODELS = {
    "replay_result.schema.json": ReplayResult,
    "replay_knowledge.schema.json": ReplayKnowledge,
    "evaluation_trace.schema.json": EvaluationTrace,
}


def _current_schema_text(model) -> str:
    return json.dumps(model.model_json_schema(), indent=2, sort_keys=True) + "\n"


@pytest.mark.parametrize("filename", sorted(_MODELS), ids=lambda f: f)
def test_schema_file_matches_current_model(filename: str) -> None:
    path = SCHEMA_DIR / filename
    model = _MODELS[filename]
    assert path.exists(), (
        f"missing schema file {path.relative_to(REPO_ROOT)}. "
        "Run `python -c \"from tests.unit.test_schemas import regenerate; regenerate()\"` "
        "to generate it."
    )
    assert path.read_text() == _current_schema_text(model), (
        f"{model.__name__} JSON schema drifted from the published file. "
        f"Regenerate {path.relative_to(REPO_ROOT)} and commit the diff alongside the "
        "model change."
    )


def regenerate() -> None:
    """Dev tooling — writes the current schema for every published model."""
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    for filename, model in _MODELS.items():
        (SCHEMA_DIR / filename).write_text(_current_schema_text(model))
