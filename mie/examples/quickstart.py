"""Runnable quickstart mirrored in the README.

Demonstrates the full path from YAML fixture → frozen store → MIE snapshot →
publishing the derived features back into the store. If you edit this file,
edit the README section that quotes it (and the test that runs it) to match.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from mie import (
    MarketIntelligenceEngine,
    NamespaceOwner,
    snapshot_to_features,
)
from mie.contracts import MarketInputs
from mie.feature_store import RAW_NAMESPACES, InMemoryFeatureStore

REPO_ROOT = Path(__file__).resolve().parents[1]


def run(profile_path: Path | None = None) -> None:
    engine = MarketIntelligenceEngine.default(
        config_path=REPO_ROOT / "config" / "mie_default.yaml",
        asset_profile_path=profile_path or REPO_ROOT / "config" / "assets" / "nifty.yaml",
    )

    # Build a minimal frozen store. Real deployments plug in a Feature Builder
    # here; for the quickstart we hand-populate just enough to pass validation.
    store = InMemoryFeatureStore()
    with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
        store.set("daily.close", [100.0 + i * 0.05 for i in range(220)])
        store.set("hourly.close", [200.0 + i * 0.05 for i in range(70)])
        store.set("hourly.adx", 22.0)
        store.set("hourly.adx_slope", 0.3)
        store.set("hourly.atr", 0.6)
        store.set("hourly.ema9", 202.0)
        store.set("hourly.ema20", 201.5)
        store.set("hourly.ema50", 200.5)
        store.set("hourly.rsi", 58.0)
        store.set("tf15.close", [200.0 + i * 0.05 for i in range(45)])
        store.set("tf15.vwap_cross_count", 1)
        store.set("tf5.close", [200.0 + i * 0.02 for i in range(45)])
        store.set("external.breadth", 0.7)
    for ns in RAW_NAMESPACES:
        store.freeze(ns)

    from mie.config import load_asset_profile

    profile = load_asset_profile(profile_path or REPO_ROOT / "config" / "assets" / "nifty.yaml")

    inputs = MarketInputs(
        snapshot_id="quickstart-1",
        sequence=0,
        session_id="quickstart",
        timestamp=datetime(2026, 1, 7, 11, 15, tzinfo=ZoneInfo("Asia/Kolkata")),
        asset=profile,
        store=store,
        previous_snapshot=None,
    )
    snapshot = engine.evaluate(inputs)

    print(f"regime          = {snapshot.market_regime.value}")
    print(f"session_phase   = {snapshot.session_phase.value}")
    print(f"trade_allowed   = {snapshot.trade_allowed}")
    print(f"confidence      = {snapshot.confidence}")
    print(f"market_quality  = {snapshot.market_quality}")
    print(f"top strategies  = {[s.strategy for s in snapshot.recommended_strategies[:3]]}")

    # Optionally publish MIE's decisions back into the store. `market.*` is the
    # only namespace this helper writes; everything else stays frozen.
    with store.as_writer(NamespaceOwner.MIE_PUBLISH):
        store.set_many(snapshot_to_features(snapshot))


if __name__ == "__main__":  # pragma: no cover - CLI entrypoint
    run()
