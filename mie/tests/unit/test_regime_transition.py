"""M3 acceptance: every ``RegimeTransition`` value is reachable, and the
detector returns ``NONE`` when ``previous`` is absent."""

from __future__ import annotations

from pathlib import Path

import pytest

from mie.config import load_config
from mie.contracts import MarketRegime, RegimeTransition
from mie.regime import RuleTransitionDetector


@pytest.fixture
def cfg(default_config_path: Path):
    return load_config(default_config_path)


# ---------------------------------------------------------------------------
# Baseline behavior
# ---------------------------------------------------------------------------


def test_none_when_no_previous(cfg) -> None:
    result = RuleTransitionDetector().detect(MarketRegime.TREND_UP, None, cfg)
    assert result.value is RegimeTransition.NONE
    assert any("no previous_snapshot" in r for r in result.reasons)


def test_none_for_same_non_range_regime(cfg) -> None:
    result = RuleTransitionDetector().detect(
        MarketRegime.TREND_UP, MarketRegime.TREND_UP, cfg
    )
    assert result.value is RegimeTransition.NONE


def test_none_for_unmapped_pair(cfg) -> None:
    # ACCUMULATION → NEWS_EVENT is not in the transition table.
    result = RuleTransitionDetector().detect(
        MarketRegime.NEWS_EVENT, MarketRegime.ACCUMULATION, cfg
    )
    assert result.value is RegimeTransition.NONE


# ---------------------------------------------------------------------------
# One test per transition value.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "previous, current, expected",
    [
        # RANGE_TO_BREAKOUT — both directions.
        (MarketRegime.RANGE, MarketRegime.BREAKOUT_UP, RegimeTransition.RANGE_TO_BREAKOUT),
        (MarketRegime.RANGE, MarketRegime.BREAKOUT_DOWN, RegimeTransition.RANGE_TO_BREAKOUT),
        # BREAKOUT_TO_TREND — up + down.
        (MarketRegime.BREAKOUT_UP, MarketRegime.TREND_UP, RegimeTransition.BREAKOUT_TO_TREND),
        (MarketRegime.BREAKOUT_DOWN, MarketRegime.TREND_DOWN, RegimeTransition.BREAKOUT_TO_TREND),
        # TREND_TO_EXHAUSTION — both trends.
        (MarketRegime.TREND_UP, MarketRegime.TREND_EXHAUSTION, RegimeTransition.TREND_TO_EXHAUSTION),
        (MarketRegime.TREND_DOWN, MarketRegime.TREND_EXHAUSTION, RegimeTransition.TREND_TO_EXHAUSTION),
        # TREND_TO_REVERSAL — via explicit REVERSAL or opposite trend flip.
        (MarketRegime.TREND_UP, MarketRegime.REVERSAL, RegimeTransition.TREND_TO_REVERSAL),
        (MarketRegime.TREND_DOWN, MarketRegime.REVERSAL, RegimeTransition.TREND_TO_REVERSAL),
        (MarketRegime.TREND_UP, MarketRegime.TREND_DOWN, RegimeTransition.TREND_TO_REVERSAL),
        (MarketRegime.TREND_DOWN, MarketRegime.TREND_UP, RegimeTransition.TREND_TO_REVERSAL),
        # REVERSAL_TO_TREND — either direction.
        (MarketRegime.REVERSAL, MarketRegime.TREND_UP, RegimeTransition.REVERSAL_TO_TREND),
        (MarketRegime.REVERSAL, MarketRegime.TREND_DOWN, RegimeTransition.REVERSAL_TO_TREND),
        # TREND_TO_RANGE — both trend directions.
        (MarketRegime.TREND_UP, MarketRegime.RANGE, RegimeTransition.TREND_TO_RANGE),
        (MarketRegime.TREND_DOWN, MarketRegime.RANGE, RegimeTransition.TREND_TO_RANGE),
        # RANGE_TO_RANGE — persistence.
        (MarketRegime.RANGE, MarketRegime.RANGE, RegimeTransition.RANGE_TO_RANGE),
        # UNKNOWN — either side unknown.
        (MarketRegime.UNKNOWN, MarketRegime.TREND_UP, RegimeTransition.UNKNOWN),
        (MarketRegime.TREND_UP, MarketRegime.UNKNOWN, RegimeTransition.UNKNOWN),
    ],
)
def test_transition_mapping(cfg, previous, current, expected) -> None:
    result = RuleTransitionDetector().detect(current, previous, cfg)
    assert result.value is expected


def test_all_nine_transitions_reachable(cfg) -> None:
    """Sweep the parametrized cases and confirm we've hit every enum value."""

    pairs = [
        (MarketRegime.RANGE, MarketRegime.BREAKOUT_UP),
        (MarketRegime.BREAKOUT_UP, MarketRegime.TREND_UP),
        (MarketRegime.TREND_UP, MarketRegime.TREND_EXHAUSTION),
        (MarketRegime.TREND_UP, MarketRegime.REVERSAL),
        (MarketRegime.REVERSAL, MarketRegime.TREND_UP),
        (MarketRegime.TREND_UP, MarketRegime.RANGE),
        (MarketRegime.RANGE, MarketRegime.RANGE),
        (MarketRegime.UNKNOWN, MarketRegime.TREND_UP),
        (MarketRegime.TREND_UP, MarketRegime.TREND_UP),  # NONE via same-regime path
    ]
    seen: set[RegimeTransition] = set()
    for prev, curr in pairs:
        result = RuleTransitionDetector().detect(curr, prev, cfg)
        seen.add(result.value)

    assert seen == set(RegimeTransition), f"missing transitions: {set(RegimeTransition) - seen}"
