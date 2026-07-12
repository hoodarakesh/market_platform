"""Market Intelligence Engine — public surface."""

from __future__ import annotations

import logging

from .config import MIEConfig, load_asset_profile, load_config
from .contracts import (
    AssetProfile,
    Direction,
    HoldingTime,
    MarketBias,
    MarketInputs,
    MarketRegime,
    MarketSnapshot,
    MarketStructure,
    PositionSize,
    RegimeTransition,
    RiskRecommendation,
    SessionPhase,
    StopLossType,
    StrategyScore,
    TargetType,
    TrendStrength,
    Volatility,
)
from .engine import MarketIntelligenceEngine
from .feature_store import InMemoryFeatureStore, MarketFeatureStore, NamespaceOwner
from .publish.snapshot_to_features import snapshot_to_features
from .recommend import DeclarativeStrategyRecommender, load_strategies
from .trace import EvaluationTrace, LayerTrace
from .validation import ValidationReport, validate_store

__all__ = [
    "MarketIntelligenceEngine",
    "MarketInputs",
    "MarketSnapshot",
    "MarketFeatureStore",
    "InMemoryFeatureStore",
    "NamespaceOwner",
    "ValidationReport",
    "validate_store",
    "EvaluationTrace",
    "LayerTrace",
    "AssetProfile",
    "MIEConfig",
    "load_config",
    "load_asset_profile",
    "load_strategies",
    "DeclarativeStrategyRecommender",
    "snapshot_to_features",
    # enums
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
]

logging.getLogger(__name__).addHandler(logging.NullHandler())

# Resolve the forward reference on MarketInputs.store now that both
# MarketInputs and MarketFeatureStore are imported into this namespace.
MarketInputs.model_rebuild(_types_namespace={"MarketFeatureStore": MarketFeatureStore})

__version__ = "0.2.1"  # + _meta raw namespace for MRE M3 provenance
