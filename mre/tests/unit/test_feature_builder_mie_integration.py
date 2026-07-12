"""M3 smoke test: a real DefaultFeatureBuilder store, fed through a real
``MarketIntelligenceEngine.evaluate_traced()``.

The M2 fixture DB only spans 5 trading days — nowhere near MIE's
``short_series_daily`` threshold (210), so the snapshot legitimately
degrades. That's fine: this test isn't checking MIE's scoring logic (that's
MIE's own suite's job) — it's checking that a store built by
``DefaultFeatureBuilder`` satisfies every contract ``evaluate_traced()``
enforces (namespace ownership, freeze state, required raw keys) without
raising, proving M2 + M3 + MIE compose correctly end to end.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from mre.feature_builder import DefaultFeatureBuilder

REPO_ROOT = Path(__file__).resolve().parents[2]
MIE_CONFIG_DIR = REPO_ROOT.parent / "mie" / "config"


@pytest.mark.skipif(
    not (MIE_CONFIG_DIR / "mie_default.yaml").exists(),
    reason="sibling mie checkout not found; skipping live MIE integration",
)
def test_feature_builder_store_is_accepted_by_evaluate_traced(repo, nifty_profile) -> None:
    from mie import MarketIntelligenceEngine
    from mie.contracts import MarketInputs
    from mie.trace import EvaluationTrace

    engine = MarketIntelligenceEngine.default(
        config_path=MIE_CONFIG_DIR / "mie_default.yaml",
        asset_profile_path=MIE_CONFIG_DIR / "assets" / "nifty.yaml",
    )
    builder = DefaultFeatureBuilder(
        session_open=nifty_profile.session_open, session_close=nifty_profile.session_close
    )

    as_of = datetime(2026, 1, 8, 11, 0, tzinfo=ZoneInfo(nifty_profile.timezone))
    store = builder.build("NIFTY", as_of, repo)

    inputs = MarketInputs(
        snapshot_id="mre-m3-smoke",
        sequence=0,
        session_id="mre-m3-smoke-session",
        timestamp=as_of,
        asset=nifty_profile,
        store=store,
        previous_snapshot=None,
    )

    snapshot, trace = engine.evaluate_traced(inputs)

    assert snapshot is not None
    assert isinstance(trace, EvaluationTrace)
    # Degraded (short history) or not, evaluate_traced() must not raise, and
    # the snapshot must carry the asset/timestamp we passed in.
    assert snapshot.timestamp == as_of
    assert snapshot.asset.symbol == nifty_profile.symbol
