"""M0 acceptance: package installs and public surface exports cleanly."""

from __future__ import annotations


def test_public_surface_importable():
    import mie

    for name in [
        "MarketIntelligenceEngine",
        "MarketInputs",
        "MarketSnapshot",
        "MarketFeatureStore",
        "AssetProfile",
        "MIEConfig",
        "load_config",
        "load_asset_profile",
        "snapshot_to_features",
        "MarketBias",
        "SessionPhase",
        "TrendStrength",
        "Volatility",
        "MarketStructure",
        "MarketRegime",
        "RegimeTransition",
        "Direction",
        "HoldingTime",
        "StopLossType",
        "TargetType",
        "PositionSize",
        "StrategyScore",
        "RiskRecommendation",
    ]:
        assert hasattr(mie, name), f"mie.{name} missing from public surface"


def test_analyzer_protocols_present():
    from mie.analyzers import base as b

    for name in [
        "ContextAnalyzer",
        "SessionAnalyzer",
        "TrendAnalyzer",
        "VolatilityAnalyzer",
        "StructureAnalyzer",
        "RegimeClassifier",
        "TransitionDetector",
        "ConfidenceScorer",
        "QualityScorer",
        "StrategyRecommender",
        "RiskRecommender",
        "LayerResult",
        "AnalyzerContext",
    ]:
        assert hasattr(b, name), f"analyzers.base.{name} missing"


def test_interface_protocols_present():
    from mie.interfaces.historical import HistoricalContextProvider
    from mie.interfaces.option_chain import OptionChainAnalyzer

    assert OptionChainAnalyzer is not None
    assert HistoricalContextProvider is not None
