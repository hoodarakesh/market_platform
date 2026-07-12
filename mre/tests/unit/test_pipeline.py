"""M4 acceptance: ``process_candle`` produces a snapshot identical to a
direct ``feature_builder.build() + mie_engine.evaluate_traced()`` call, and
``deterministic_id`` is a pure function of ``(instrument, timestamp)``."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from mre.contracts import ReplayConfig
from mre.engine.pipeline import deterministic_id, process_candle
from mre.feature_builder import DefaultFeatureBuilder
from tests.fixtures.repository_db import IST, NIFTY

REPO_ROOT = Path(__file__).resolve().parents[2]
MIE_CONFIG_DIR = REPO_ROOT.parent / "mie" / "config"


# ---------------------------------------------------------------------------
# deterministic_id
# ---------------------------------------------------------------------------


def test_deterministic_id_same_inputs_same_output() -> None:
    t = datetime(2026, 1, 8, 11, 0, tzinfo=IST)
    assert deterministic_id(NIFTY, t) == deterministic_id(NIFTY, t)


def test_deterministic_id_differs_by_timestamp() -> None:
    t1 = datetime(2026, 1, 8, 11, 0, tzinfo=IST)
    t2 = datetime(2026, 1, 8, 11, 1, tzinfo=IST)
    assert deterministic_id(NIFTY, t1) != deterministic_id(NIFTY, t2)


def test_deterministic_id_differs_by_instrument() -> None:
    t = datetime(2026, 1, 8, 11, 0, tzinfo=IST)
    assert deterministic_id("A", t) != deterministic_id("B", t)


def test_deterministic_id_rejects_empty_instrument() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        deterministic_id("", datetime(2026, 1, 8, 11, 0, tzinfo=IST))


def test_deterministic_id_is_not_a_uuid() -> None:
    """Sanity check: the id is legible and stable, not a random uuid4 hex."""
    t = datetime(2026, 1, 8, 11, 0, tzinfo=IST)
    result = deterministic_id(NIFTY, t)
    assert NIFTY in result
    assert "2026-01-08" in result


# ---------------------------------------------------------------------------
# process_candle == direct build() + evaluate_traced()
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not (MIE_CONFIG_DIR / "mie_default.yaml").exists(),
    reason="sibling mie checkout not found; skipping live MIE integration",
)
def test_process_candle_matches_direct_evaluate_traced(repo, nifty_profile) -> None:
    from mie import MarketIntelligenceEngine

    from mre.context import ReplayContext

    engine = MarketIntelligenceEngine.default(
        config_path=MIE_CONFIG_DIR / "mie_default.yaml",
        asset_profile_path=MIE_CONFIG_DIR / "assets" / "nifty.yaml",
    )
    builder = DefaultFeatureBuilder(
        session_open=nifty_profile.session_open, session_close=nifty_profile.session_close
    )
    as_of = datetime(2026, 1, 8, 11, 0, tzinfo=IST)

    # Path A: direct calls, bypassing the pipeline entirely.
    from mie.contracts import MarketInputs

    direct_store = builder.build(NIFTY, as_of, repo)
    direct_inputs = MarketInputs(
        snapshot_id=deterministic_id(NIFTY, as_of),
        sequence=0,
        session_id="direct-session",
        timestamp=as_of,
        asset=nifty_profile,
        store=direct_store,
        previous_snapshot=None,
    )
    direct_snapshot, direct_trace = engine.evaluate_traced(direct_inputs)

    # Path B: through process_candle / ReplayContext.
    cfg = ReplayConfig(
        replay_id="r",
        session_id="direct-session",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=as_of.date(),
        publish_market_features=False,  # keep the store comparison apples-to-apples
    )
    ctx = ReplayContext(replay_id="r", session_id="direct-session", instrument=NIFTY)
    pipeline_snapshot, pipeline_trace = process_candle(
        as_of, cfg, ctx, repo, builder, engine, strategy=None
    )

    assert pipeline_snapshot.model_dump_json() == direct_snapshot.model_dump_json()
    assert pipeline_trace is not None
    assert pipeline_trace.evaluation.equals_ignoring_timing(direct_trace)

    # process_candle must have advanced the context correctly.
    assert ctx.sequence == 1
    assert ctx.current_time == as_of
    assert ctx.previous_snapshot is pipeline_snapshot


@pytest.mark.skipif(
    not (MIE_CONFIG_DIR / "mie_default.yaml").exists(),
    reason="sibling mie checkout not found; skipping live MIE integration",
)
def test_process_candle_trace_disabled_uses_plain_evaluate(repo, nifty_profile) -> None:
    from mie import MarketIntelligenceEngine

    from mre.context import ReplayContext

    engine = MarketIntelligenceEngine.default(
        config_path=MIE_CONFIG_DIR / "mie_default.yaml",
        asset_profile_path=MIE_CONFIG_DIR / "assets" / "nifty.yaml",
    )
    builder = DefaultFeatureBuilder(
        session_open=nifty_profile.session_open, session_close=nifty_profile.session_close
    )
    as_of = datetime(2026, 1, 8, 11, 0, tzinfo=IST)

    cfg = ReplayConfig(
        replay_id="r",
        session_id="no-trace-session",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=as_of.date(),
        trace_enabled=False,
    )
    ctx = ReplayContext(replay_id="r", session_id="no-trace-session", instrument=NIFTY)
    snapshot, trace = process_candle(as_of, cfg, ctx, repo, builder, engine, strategy=None)

    assert snapshot is not None
    assert trace is None


@pytest.mark.skipif(
    not (MIE_CONFIG_DIR / "mie_default.yaml").exists(),
    reason="sibling mie checkout not found; skipping live MIE integration",
)
def test_process_candle_publishes_market_features_when_enabled(repo, nifty_profile) -> None:
    from mie import MarketIntelligenceEngine

    from mre.context import ReplayContext

    engine = MarketIntelligenceEngine.default(
        config_path=MIE_CONFIG_DIR / "mie_default.yaml",
        asset_profile_path=MIE_CONFIG_DIR / "assets" / "nifty.yaml",
    )
    builder = DefaultFeatureBuilder(
        session_open=nifty_profile.session_open, session_close=nifty_profile.session_close
    )
    as_of = datetime(2026, 1, 8, 11, 0, tzinfo=IST)

    cfg = ReplayConfig(
        replay_id="r",
        session_id="publish-session",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=as_of.date(),
        publish_market_features=True,
    )
    ctx = ReplayContext(replay_id="r", session_id="publish-session", instrument=NIFTY)

    # Publishing writes market.* to the (internal, discarded) store under
    # MIE_PUBLISH; success here means the namespace-ownership dance worked.
    snapshot, _ = process_candle(as_of, cfg, ctx, repo, builder, engine, strategy=None)

    assert ctx.previous_store is None  # store_stores defaults to False
    assert snapshot is not None


@pytest.mark.skipif(
    not (MIE_CONFIG_DIR / "mie_default.yaml").exists(),
    reason="sibling mie checkout not found; skipping live MIE integration",
)
def test_process_candle_invokes_strategy_hook(repo, nifty_profile) -> None:
    from mie import MarketIntelligenceEngine

    from mre.context import ReplayContext

    class _SpyPlugin:
        def __init__(self) -> None:
            self.seen: list[str] = []

        def on_snapshot(self, snapshot, config, ctx) -> None:
            self.seen.append(snapshot.snapshot_id)

    engine = MarketIntelligenceEngine.default(
        config_path=MIE_CONFIG_DIR / "mie_default.yaml",
        asset_profile_path=MIE_CONFIG_DIR / "assets" / "nifty.yaml",
    )
    builder = DefaultFeatureBuilder(
        session_open=nifty_profile.session_open, session_close=nifty_profile.session_close
    )
    as_of = datetime(2026, 1, 8, 11, 0, tzinfo=IST)
    cfg = ReplayConfig(
        replay_id="r",
        session_id="strategy-session",
        instrument=NIFTY,
        asset_profile=nifty_profile,
        session_date=as_of.date(),
    )
    ctx = ReplayContext(replay_id="r", session_id="strategy-session", instrument=NIFTY)
    plugin = _SpyPlugin()

    snapshot, _ = process_candle(as_of, cfg, ctx, repo, builder, engine, strategy=plugin)

    assert plugin.seen == [snapshot.snapshot_id]
