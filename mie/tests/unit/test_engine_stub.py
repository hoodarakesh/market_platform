"""M0 leftover: engine constructor holds all DI slots; ``_load_configs`` helper works.

The evaluate() and default() paths get their own M6 tests
(``test_engine_evaluate.py``); this file keeps the small
construction-level checks against a stub to guarantee the DI seam still
compiles even if all analyzers get swapped out.
"""

from __future__ import annotations

from pathlib import Path

from mie import MarketIntelligenceEngine
from mie.config import load_config


class _Stub:
    """Placeholder analyzer / scorer / recommender for constructor smoke test."""

    def analyze(self, *args, **kwargs):  # pragma: no cover - stub
        raise NotImplementedError

    classify = detect = score = recommend = analyze


def test_engine_constructor_accepts_all_slots(default_config_path: Path) -> None:
    cfg = load_config(default_config_path)
    engine = MarketIntelligenceEngine(
        context_analyzer=_Stub(),
        session_analyzer=_Stub(),
        trend_analyzer=_Stub(),
        volatility_analyzer=_Stub(),
        structure_analyzer=_Stub(),
        regime_classifier=_Stub(),
        transition_detector=_Stub(),
        confidence_scorer=_Stub(),
        quality_scorer=_Stub(),
        strategy_recommender=_Stub(),
        risk_recommender=_Stub(),
        config=cfg,
    )
    assert engine is not None


def test_load_configs_helper(default_config_path: Path, nifty_asset_path: Path) -> None:
    cfg, profile = MarketIntelligenceEngine._load_configs(default_config_path, nifty_asset_path)
    assert cfg.scoring.min_confidence_to_trade == 40
    assert profile.symbol == "NIFTY"
