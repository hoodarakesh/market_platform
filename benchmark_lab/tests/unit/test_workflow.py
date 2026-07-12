"""Integration tests for ``curation.workflow`` -- ``add_session``,
``add_batch``, ``review_session`` wired to a real MRE replay + MIE engine
against a small fixture DB (§Acceptance: `benchmark add` end-to-end)."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest
from platform_contracts.benchmark import BenchmarkStatus
from platform_contracts.ground_truth import GroundTruthStatus

from benchmark_lab.atomic_io import atomic_write_yaml, read_json, read_yaml
from benchmark_lab.config import AssistantConfig
from benchmark_lab.curation.workflow import add_batch, add_session, review_session
from benchmark_lab.dataset.manager import BenchmarkManager
from benchmark_lab.errors import SessionExistsError
from tests.fixtures.sqlite_db import build_sqlite_fixture_db

REPO_ROOT = Path(__file__).resolve().parents[2]
MIE_CONFIG_DIR = REPO_ROOT.parent / "mie" / "config"

pytestmark = pytest.mark.skipif(
    not (MIE_CONFIG_DIR / "mie_default.yaml").exists(),
    reason="sibling mie checkout not found; skipping live MIE integration",
)

INSTRUMENT = "NIFTY"
SESSION_DATE = date(2026, 1, 15)
TRADING_DAYS = [SESSION_DATE - timedelta(days=i) for i in range(10, -1, -1) if (SESSION_DATE - timedelta(days=i)).weekday() < 5]


@pytest.fixture(scope="module")
def fixture_db_path(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("bl_repo") / "option_history.db"
    return build_sqlite_fixture_db(path, instrument=INSTRUMENT, trading_days=TRADING_DAYS)


@pytest.fixture
def repo(fixture_db_path):
    from mre.repository import SqliteHistoricalRepository

    r = SqliteHistoricalRepository(fixture_db_path)
    try:
        yield r
    finally:
        r.close()


@pytest.fixture
def nifty_asset_profile():
    from mie.contracts import AssetProfile

    return AssetProfile(
        symbol=INSTRUMENT,
        exchange="NSE",
        instrument_type="INDEX",
        lot_size=50,
        tick_size=0.05,
        currency="INR",
        session_open=time(9, 15),
        session_close=time(15, 30),
        pre_open_start=time(9, 0),
        expiry_weekday="THURSDAY",
        timezone="Asia/Kolkata",
    )


@pytest.fixture
def mie_engine():
    from mie import MarketIntelligenceEngine

    return MarketIntelligenceEngine.default(
        config_path=MIE_CONFIG_DIR / "mie_default.yaml",
        asset_profile_path=MIE_CONFIG_DIR / "assets" / "nifty.yaml",
    )


@pytest.fixture
def feature_builder(nifty_asset_profile):
    from mre.feature_builder import DefaultFeatureBuilder

    return DefaultFeatureBuilder(
        session_open=nifty_asset_profile.session_open,
        session_close=nifty_asset_profile.session_close,
    )


@pytest.fixture
def knowledge_config():
    from mre.config import KnowledgeConfig

    return KnowledgeConfig()


def _base_kwargs(paths, manager, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config):
    return dict(
        asset_profile=nifty_asset_profile,
        paths=paths,
        manager=manager,
        repository=repo,
        feature_builder=feature_builder,
        mie_engine=mie_engine,
        database_path=fixture_db_path,
        assistant_config=AssistantConfig(),
        knowledge_config=knowledge_config,
        added_by="rakesh",
        mre_version="1.0.0",
        mie_version="1.0.0",
    )


def _mark_reviewed_editor(gt_path: Path) -> None:
    """Stand-in for `$EDITOR`: rewrites the draft as reviewed."""
    payload = read_yaml(gt_path)
    payload["_status"] = "reviewed"
    payload["_reviewer"] = "rakesh"
    payload["_reviewed_at"] = datetime(2026, 7, 11, 10, 0).isoformat()
    payload.pop("_reasoning", None)
    atomic_write_yaml(gt_path, payload)


def _noop_editor(gt_path: Path) -> None:
    pass


def test_add_session_with_review_produces_all_five_files_and_curates(
    paths, fixed_clock, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
) -> None:
    manager = BenchmarkManager(paths, fixed_clock, dataset_version="1.0")
    kwargs = _base_kwargs(
        paths, manager, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
    )

    gt = add_session(
        instrument=INSTRUMENT, session_date=SESSION_DATE, editor=_mark_reviewed_editor, **kwargs
    )

    assert gt.status == GroundTruthStatus.REVIEWED
    session_id = f"{INSTRUMENT}-{SESSION_DATE.isoformat()}"
    for name in ("metadata.yaml", "ground_truth.yaml", "validation.yaml", "replay.json"):
        assert (paths.session_dir(session_id) / name).exists(), name
    # replay_knowledge.json is only guaranteed when build_knowledge() didn't
    # degenerate to None -- assert it landed, since this fixture has data.
    assert paths.replay_knowledge_file(session_id).exists()

    metadata = manager.read_metadata(session_id)
    assert metadata.benchmark_status == BenchmarkStatus.CURATED

    index = manager.reindex()
    assert index.sessions[0].session_id == session_id
    assert index.sessions[0].benchmark_status == BenchmarkStatus.CURATED

    replay_payload = read_json(paths.replay_file(session_id))
    assert replay_payload["summary"]["total_candles"] == 375


def test_add_session_no_review_leaves_draft(
    paths, fixed_clock, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
) -> None:
    manager = BenchmarkManager(paths, fixed_clock, dataset_version="1.0")
    kwargs = _base_kwargs(
        paths, manager, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
    )

    gt = add_session(instrument=INSTRUMENT, session_date=SESSION_DATE, no_review=True, **kwargs)

    assert gt.status == GroundTruthStatus.DRAFT_NEEDS_REVIEW
    session_id = f"{INSTRUMENT}-{SESSION_DATE.isoformat()}"
    assert not manager.is_committed(session_id)
    assert manager.reindex().sessions == []


def test_add_session_twice_raises(
    paths, fixed_clock, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
) -> None:
    manager = BenchmarkManager(paths, fixed_clock, dataset_version="1.0")
    kwargs = _base_kwargs(
        paths, manager, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
    )
    add_session(instrument=INSTRUMENT, session_date=SESSION_DATE, no_review=True, **kwargs)
    with pytest.raises(SessionExistsError):
        add_session(instrument=INSTRUMENT, session_date=SESSION_DATE, no_review=True, **kwargs)


def test_add_batch_never_opens_editor_and_produces_drafts(
    paths, fixed_clock, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
) -> None:
    manager = BenchmarkManager(paths, fixed_clock, dataset_version="1.0")
    kwargs = _base_kwargs(
        paths, manager, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
    )
    call_count = 0

    def counting_editor(_path: Path) -> None:
        nonlocal call_count
        call_count += 1

    sessions = [(INSTRUMENT, SESSION_DATE), (INSTRUMENT, SESSION_DATE - timedelta(days=1))]
    results = add_batch(sessions, editor=counting_editor, **kwargs)

    assert len(results) == 2
    assert all(gt.status == GroundTruthStatus.DRAFT_NEEDS_REVIEW for gt in results)
    assert call_count == 0
    assert manager.reindex().sessions == []


def test_review_session_finalizes_a_draft(
    paths, fixed_clock, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
) -> None:
    manager = BenchmarkManager(paths, fixed_clock, dataset_version="1.0")
    kwargs = _base_kwargs(
        paths, manager, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
    )
    add_session(instrument=INSTRUMENT, session_date=SESSION_DATE, no_review=True, **kwargs)
    session_id = f"{INSTRUMENT}-{SESSION_DATE.isoformat()}"
    assert not manager.is_committed(session_id)

    gt = review_session(
        session_id,
        paths=paths,
        manager=manager,
        asset_profile=nifty_asset_profile,
        added_by="rakesh",
        mre_version="1.0.0",
        mie_version="1.0.0",
        assistant_version="1.0",
        editor=_mark_reviewed_editor,
    )

    assert gt.status == GroundTruthStatus.REVIEWED
    assert manager.is_committed(session_id)
    assert manager.read_metadata(session_id).benchmark_status == BenchmarkStatus.CURATED


def test_review_session_leaves_draft_when_editor_does_not_mark_reviewed(
    paths, fixed_clock, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
) -> None:
    manager = BenchmarkManager(paths, fixed_clock, dataset_version="1.0")
    kwargs = _base_kwargs(
        paths, manager, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
    )
    add_session(instrument=INSTRUMENT, session_date=SESSION_DATE, no_review=True, **kwargs)
    session_id = f"{INSTRUMENT}-{SESSION_DATE.isoformat()}"

    gt = review_session(
        session_id,
        paths=paths,
        manager=manager,
        asset_profile=nifty_asset_profile,
        added_by="rakesh",
        mre_version="1.0.0",
        mie_version="1.0.0",
        assistant_version="1.0",
        editor=_noop_editor,
    )

    assert gt.status == GroundTruthStatus.DRAFT_NEEDS_REVIEW
    assert not manager.is_committed(session_id)


def test_session_is_reproducible_from_database_alone(
    paths, fixed_clock, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
) -> None:
    """Acceptance: given only the committed session's stored artifacts plus
    the historical database, replay + knowledge regenerate byte-identically
    (content-identical -- manifest/benchmark timing fields legitimately
    vary by wall-clock at generation time, which is exactly what MRE's own
    ``equals_ignoring_timing`` excludes). No external manual input needed:
    (instrument, date) recoverable from the session_id alone, plus the same
    DB, is sufficient to regenerate everything.
    """
    from mre.contracts import ReplayConfig, ReplayResult
    from mre.engine import ReplayEngine
    from mre.report.knowledge import build_knowledge

    manager = BenchmarkManager(paths, fixed_clock, dataset_version="1.0")
    kwargs = _base_kwargs(
        paths, manager, repo, feature_builder, mie_engine, nifty_asset_profile, fixture_db_path, knowledge_config
    )
    add_session(
        instrument=INSTRUMENT, session_date=SESSION_DATE, editor=_mark_reviewed_editor, **kwargs
    )
    session_id = f"{INSTRUMENT}-{SESSION_DATE.isoformat()}"

    stored_replay = ReplayResult.model_validate(read_json(paths.replay_file(session_id)))
    stored_knowledge_payload = read_json(paths.replay_knowledge_file(session_id))

    # Regenerate purely from (instrument, date) + the same historical
    # database -- nothing from the first run is reused in-process.
    replay_config = ReplayConfig(
        replay_id=session_id,
        session_id=session_id,
        instrument=INSTRUMENT,
        asset_profile=nifty_asset_profile,
        session_date=SESSION_DATE,
    )
    fresh_engine = ReplayEngine(
        config=replay_config,
        repository=repo,
        feature_builder=feature_builder,
        mie_engine=mie_engine,
        database_path=fixture_db_path,
    )
    regenerated_result = fresh_engine.run_full_session()
    regenerated_knowledge = build_knowledge(
        replay_id=session_id,
        session_id=session_id,
        instrument=INSTRUMENT,
        session_date=SESSION_DATE,
        timeline=regenerated_result.timeline,
        config=knowledge_config,
    )

    assert stored_replay.equals_ignoring_timing(regenerated_result)
    assert stored_knowledge_payload == json.loads(regenerated_knowledge.model_dump_json())
