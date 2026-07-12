"""Curation workflow — ``add`` / ``add-batch`` / ``review`` (§CLI commands).

``add_session``: replay (MRE) -> assist (Ground Truth Assistant) -> editor
(unless ``no_review``) -> validate -> commit -> reindex. ``add_batch`` is
the same with ``no_review`` forced True and no editor, looped over a list
of sessions. ``review_session`` re-opens an existing session's ground truth
(draft or already-reviewed) in the editor and commits/updates it if the
edit lands on ``reviewed``.

This module (unlike ``ground_truth_assistant/``) freely imports MIE — it
has to, to run an actual replay through it.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from mre.contracts import ReplayConfig
from mre.engine import ReplayEngine
from mre.report.knowledge import build_knowledge
from platform_contracts.ground_truth import GroundTruth, GroundTruthStatus

from ..atomic_io import atomic_write_yaml, read_yaml
from ..dataset.paths import parse_session_id, session_id_for
from ..errors import SessionExistsError, SessionNotFoundError
from ..ground_truth_assistant import generate_draft
from .editor import open_in_editor

if TYPE_CHECKING:
    from pathlib import Path

    from mie import MarketIntelligenceEngine
    from mie.contracts import AssetProfile
    from mre.config import KnowledgeConfig
    from mre.feature_builder.protocol import FeatureBuilder
    from mre.repository.protocol import HistoricalDataRepository
    from mre.strategy.protocol import StrategyPlugin

    from ..config import AssistantConfig
    from ..dataset.manager import BenchmarkManager
    from ..dataset.paths import BenchmarkPaths


def add_session(
    *,
    instrument: str,
    session_date: date,
    asset_profile: AssetProfile,
    paths: BenchmarkPaths,
    manager: BenchmarkManager,
    repository: HistoricalDataRepository,
    feature_builder: FeatureBuilder,
    mie_engine: MarketIntelligenceEngine,
    database_path: str | Path,
    assistant_config: AssistantConfig,
    knowledge_config: KnowledgeConfig,
    added_by: str,
    mre_version: str,
    mie_version: str,
    no_review: bool = False,
    editor: Callable[[Path], None] = open_in_editor,
    strategy: StrategyPlugin | None = None,
) -> GroundTruth:
    """Run replay + assistance for one session, then commit or leave draft.

    Refuses if the session already has a draft or is already committed —
    use ``review_session`` to continue work on an existing one.
    """
    session_id = session_id_for(instrument, session_date)
    if manager.is_committed(session_id) or paths.ground_truth_file(session_id).exists():
        raise SessionExistsError(f"session {session_id!r} already has a draft or is committed")

    replay_config = ReplayConfig(
        replay_id=session_id,
        session_id=session_id,
        instrument=instrument,
        asset_profile=asset_profile,
        session_date=session_date,
    )
    engine = ReplayEngine(
        config=replay_config,
        repository=repository,
        feature_builder=feature_builder,
        mie_engine=mie_engine,
        database_path=database_path,
        strategy=strategy,
    )
    result = engine.run_full_session()
    replay_json = json.loads(result.model_dump_json())

    knowledge = build_knowledge(
        replay_id=session_id,
        session_id=session_id,
        instrument=instrument,
        session_date=session_date,
        timeline=result.timeline,
        config=knowledge_config,
    )
    replay_knowledge_json = (
        json.loads(knowledge.model_dump_json()) if knowledge is not None else None
    )

    draft = generate_draft(
        instrument=instrument,
        session_date=session_date,
        session_open=asset_profile.session_open,
        session_close=asset_profile.session_close,
        expiry_weekday=asset_profile.expiry_weekday,
        session_tzinfo=ZoneInfo(asset_profile.timezone),
        repository=repository,
        config=assistant_config,
    )
    manager.write_draft(session_id, draft, replay_json, replay_knowledge_json)

    if no_review:
        return draft

    editor(paths.ground_truth_file(session_id))
    edited = GroundTruth.model_validate(read_yaml(paths.ground_truth_file(session_id)))
    _finalize_edit(
        session_id,
        instrument,
        session_date,
        edited,
        was_committed=False,
        paths=paths,
        manager=manager,
        asset_profile=asset_profile,
        added_by=added_by,
        mre_version=mre_version,
        mie_version=mie_version,
        assistant_version=assistant_config.version,
    )
    return edited


def add_batch(
    sessions: list[tuple[str, date]],
    **kwargs,
) -> list[GroundTruth]:
    """Bulk add with assistance only -- always drafts, never opens an
    editor, never marks reviewed (§CLI: ``add-batch``)."""
    kwargs.pop("no_review", None)
    kwargs.pop("editor", None)
    return [
        add_session(instrument=instrument, session_date=session_date, no_review=True, **kwargs)
        for instrument, session_date in sessions
    ]


def review_session(
    session_id: str,
    *,
    paths: BenchmarkPaths,
    manager: BenchmarkManager,
    asset_profile: AssetProfile,
    added_by: str,
    mre_version: str,
    mie_version: str,
    assistant_version: str,
    editor: Callable[[Path], None] = open_in_editor,
) -> GroundTruth:
    """Open an existing session's ground truth in ``$EDITOR``. Commits (or
    updates, with a revision bump, if already committed) when the edit
    lands on ``reviewed``; otherwise just persists the draft edit.
    """
    if not paths.ground_truth_file(session_id).exists():
        raise SessionNotFoundError(f"no session {session_id!r}")

    instrument, session_date = parse_session_id(session_id)
    was_committed = manager.is_committed(session_id)

    editor(paths.ground_truth_file(session_id))
    edited = GroundTruth.model_validate(read_yaml(paths.ground_truth_file(session_id)))
    _finalize_edit(
        session_id,
        instrument,
        session_date,
        edited,
        was_committed=was_committed,
        paths=paths,
        manager=manager,
        asset_profile=asset_profile,
        added_by=added_by,
        mre_version=mre_version,
        mie_version=mie_version,
        assistant_version=assistant_version,
    )
    return edited


def _finalize_edit(
    session_id: str,
    instrument: str,
    session_date: date,
    edited: GroundTruth,
    *,
    was_committed: bool,
    paths: BenchmarkPaths,
    manager: BenchmarkManager,
    asset_profile: AssetProfile,
    added_by: str,
    mre_version: str,
    mie_version: str,
    assistant_version: str,
) -> None:
    """Shared tail of ``add_session``/``review_session`` after the editor
    closes: persist a still-draft edit as-is, or commit/update a reviewed
    one (first commit vs. revision-bump update depends on ``was_committed``).
    """
    if edited.status != GroundTruthStatus.REVIEWED:
        atomic_write_yaml(
            paths.ground_truth_file(session_id), edited.model_dump(mode="json", by_alias=True)
        )
        return

    if was_committed:
        manager.update_reviewed(session_id, edited)
    else:
        categories = _derive_categories(edited, _is_expiry_weekday(asset_profile, session_date))
        manager.commit_reviewed(
            session_id,
            instrument,
            session_date,
            edited,
            categories=categories,
            added_by=added_by,
            mre_version=mre_version,
            mie_version=mie_version,
            assistant_version=assistant_version,
        )


def _is_expiry_weekday(asset_profile: AssetProfile, session_date: date) -> bool:
    return (
        asset_profile.expiry_weekday is not None
        and session_date.strftime("%A").upper() == asset_profile.expiry_weekday.upper()
    )


def _derive_categories(ground_truth: GroundTruth, is_expiry_weekday: bool) -> list[str]:
    categories = [ground_truth.market_type.value.lower()]
    if is_expiry_weekday:
        categories.append("expiry")
    return categories


__all__ = ["add_session", "add_batch", "review_session"]
