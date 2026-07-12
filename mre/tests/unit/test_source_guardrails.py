"""M0 acceptance: enforce CLAUDE.md hard rules #3, #4, and #6 as source scans.

Rule #3: no strategy names in ``src/mre/`` (seeded strategy list is source-of-truth in mie).
Rule #4: no BUY/SELL/ORDER/EXECUTE tokens as identifiers.
Rule #6: no asset names (NIFTY / BANKNIFTY / SENSEX / VIX) in ``src/mre/``.

Each check scans ``src/mre/**/*.py`` and flags any hit as a word-boundary
match — so ``ORDER BY`` in a comment or ``executor`` as a substring don't
trip the guard, but ``ORDER`` as an identifier or literal does.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src" / "mre"

# The seeded MIE strategy names live in the sibling mie checkout.
# We tolerate its absence in an isolated checkout by hardcoding the seed list
# here — kept in sync with mie/config/strategies.yaml by test_strategy_names_seed_current.
SEEDED_STRATEGY_NAMES = ["CE_MOMENTUM", "PE_MOMENTUM", "ORB", "MEAN_REVERSION", "OPTION_SELLING"]

# Broker-action tokens forbidden as identifiers or bare literals.
BROKER_TOKENS = ["BUY", "SELL", "EXECUTE"]
# ORDER is common enough as a SQL keyword ("ORDER BY") that we relax it to a
# quoted or all-caps identifier match; the SQL-only occurrences we allow are
# always inside strings or comments matching "ORDER BY".

ASSET_NAMES = ["NIFTY", "BANKNIFTY", "SENSEX", "VIX"]


def _src_files() -> list[Path]:
    return sorted(SRC_DIR.rglob("*.py"))


def _scan(pattern: re.Pattern[str]) -> list[tuple[Path, int, str]]:
    hits: list[tuple[Path, int, str]] = []
    for path in _src_files():
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            if pattern.search(line):
                hits.append((path.relative_to(REPO_ROOT), lineno, line.strip()))
    return hits


@pytest.mark.parametrize("name", SEEDED_STRATEGY_NAMES)
def test_no_strategy_name_in_src(name: str) -> None:
    pattern = re.compile(rf"\b{re.escape(name)}\b")
    hits = _scan(pattern)
    assert not hits, (
        f"strategy name {name!r} appears in src/mre/: {hits}. "
        "Strategy identity belongs in mie/config/strategies.yaml only."
    )


@pytest.mark.parametrize("token", BROKER_TOKENS)
def test_no_broker_action_token_in_src(token: str) -> None:
    pattern = re.compile(rf"\b{token}\b")
    hits = _scan(pattern)
    assert not hits, (
        f"broker-action token {token!r} appears in src/mre/: {hits}. "
        "MRE does not execute orders — that logic belongs downstream."
    )


def test_no_order_identifier_in_src() -> None:
    """``ORDER`` as a bare identifier is banned, but SQL ``ORDER BY`` in a
    string is fine (M2 will need it in repository queries). Enforce the
    stricter form: ``ORDER`` NOT immediately followed by whitespace + ``BY``."""
    pattern = re.compile(r"\bORDER\b(?!\s+BY\b)")
    hits = _scan(pattern)
    assert not hits, (
        f"non-SQL ORDER token appears in src/mre/: {hits}. "
        "MRE does not model broker orders."
    )


@pytest.mark.parametrize("name", ASSET_NAMES)
def test_no_asset_name_in_src(name: str) -> None:
    pattern = re.compile(rf"\b{re.escape(name)}\b")
    hits = _scan(pattern)
    assert not hits, (
        f"asset name {name!r} appears in src/mre/: {hits}. "
        "Asset identity flows in through AssetProfile, not literals."
    )


def test_strategy_names_seed_current() -> None:
    """Sanity check: the seed list above matches mie's strategies.yaml when
    both packages are checked out side by side. Skipped if MIE isn't visible.
    """
    mie_strategies = REPO_ROOT.parent / "mie" / "config" / "strategies.yaml"
    if not mie_strategies.exists():
        pytest.skip("mie strategies.yaml not visible; skipping cross-check")
    raw = yaml.safe_load(mie_strategies.read_text()) or {}
    actual = sorted(raw.get("strategies", {}).keys())
    expected = sorted(SEEDED_STRATEGY_NAMES)
    assert actual == expected, (
        "SEEDED_STRATEGY_NAMES in this test file is out of sync with "
        f"mie/config/strategies.yaml (actual={actual}, expected={expected})."
    )
