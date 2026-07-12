"""``benchmark`` — Click CLI for curating the Market Benchmark dataset.

Commands that only browse the dataset (``list``/``show``/``stats``/
``validate``/``lock``/``unlock``/``deprecate``/``remove``/``reindex``) never
import ``mie``/``mre`` — only ``add``/``add-batch``/``review`` do, via
``_build_replay_resources``, since those are the only commands that
actually run a replay.
"""

from __future__ import annotations

import getpass
import importlib
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import click
import yaml

from .atomic_io import read_yaml
from .clock import Clock
from .config import BenchmarkLabConfig, load_config
from .curation.workflow import add_session, review_session
from .dataset.manager import BenchmarkManager
from .dataset.paths import BenchmarkPaths, parse_session_id, session_id_for
from .errors import BenchmarkLabError

DEFAULT_CONFIG_PATH = "config/benchmark_lab_config.yaml"


@click.group()
@click.option("--config", "config_path", default=DEFAULT_CONFIG_PATH, show_default=True)
@click.pass_context
def cli(ctx: click.Context, config_path: str) -> None:
    """Benchmark dataset curation CLI."""
    ctx.ensure_object(dict)
    cfg = load_config(config_path)
    paths = BenchmarkPaths(cfg.dataset.root)
    paths.ensure_scaffold()
    manager = BenchmarkManager(paths, Clock(), dataset_version=cfg.lineage.dataset_version)
    ctx.obj["config"] = cfg
    ctx.obj["paths"] = paths
    ctx.obj["manager"] = manager


def _current_user() -> str:
    return getpass.getuser()


def _package_version(module_name: str) -> str:
    try:
        return getattr(importlib.import_module(module_name), "__version__", "unknown")
    except ImportError:
        return "unknown"


def _fail(message: str) -> None:
    click.echo(f"Error: {message}", err=True)
    sys.exit(1)


def _build_replay_resources(cfg: BenchmarkLabConfig, instrument: str):
    """The MRE/MIE objects needed to run one replay. Local imports so a
    pure dataset-browsing command never needs mie/mre importable."""
    from mie import MarketIntelligenceEngine
    from mie.contracts import AssetProfile
    from mre.feature_builder import DefaultFeatureBuilder
    from mre.repository import SqliteHistoricalRepository

    asset_path = Path(cfg.replay.mie_assets_dir) / f"{instrument.lower()}.yaml"
    asset_profile = AssetProfile.model_validate(read_yaml(asset_path))
    mie_engine = MarketIntelligenceEngine.default(
        config_path=cfg.replay.mie_config_path,
        asset_profile_path=asset_path,
    )
    repository = SqliteHistoricalRepository(cfg.replay.database_path)
    feature_builder = DefaultFeatureBuilder(
        session_open=asset_profile.session_open, session_close=asset_profile.session_close
    )
    return asset_profile, mie_engine, repository, feature_builder


def _run_add(
    cfg: BenchmarkLabConfig,
    paths,
    manager,
    instrument: str,
    session_date: date,
    asset_profile,
    mie_engine,
    repository,
    feature_builder,
    **kwargs,
):
    from mre.config import KnowledgeConfig

    return add_session(
        instrument=instrument,
        session_date=session_date,
        asset_profile=asset_profile,
        paths=paths,
        manager=manager,
        repository=repository,
        feature_builder=feature_builder,
        mie_engine=mie_engine,
        database_path=cfg.replay.database_path,
        assistant_config=cfg.assistant,
        knowledge_config=KnowledgeConfig(),
        added_by=_current_user(),
        mre_version=_package_version("mre"),
        mie_version=_package_version("mie"),
        **kwargs,
    )


# ---------------------------------------------------------------------------
# add / add-batch / review
# ---------------------------------------------------------------------------


@cli.command()
@click.argument("instrument")
@click.argument("session_date")
@click.option("--no-review", is_flag=True, default=False)
@click.pass_context
def add(ctx: click.Context, instrument: str, session_date: str, no_review: bool) -> None:
    """Add ONE session: replay -> assist -> editor -> commit."""
    cfg = ctx.obj["config"]
    paths = ctx.obj["paths"]
    manager = ctx.obj["manager"]
    d = date.fromisoformat(session_date)

    try:
        resources = _build_replay_resources(cfg, instrument)
        gt = _run_add(cfg, paths, manager, instrument, d, *resources, no_review=no_review)
    except BenchmarkLabError as e:
        _fail(str(e))
        return

    sid = session_id_for(instrument, d)
    if gt.status.value == "reviewed":
        click.echo(f"Committed {sid} (CURATED).")
    else:
        click.echo(f"Draft written for {sid} ({paths.ground_truth_file(sid)}).")


@cli.command("add-batch")
@click.argument("sessions_file", type=click.Path(exists=True))
@click.pass_context
def add_batch_cmd(ctx: click.Context, sessions_file: str) -> None:
    """Bulk add from a YAML list of ``{instrument, date}`` -- always
    drafts, never opens an editor. Replay resources (MIE engine, DB
    connection) are built once per distinct instrument, not per session.
    """
    cfg = ctx.obj["config"]
    paths = ctx.obj["paths"]
    manager = ctx.obj["manager"]

    raw = yaml.safe_load(Path(sessions_file).read_text()) or []
    resources_by_instrument: dict[str, tuple] = {}
    count = 0
    for item in raw:
        instrument = item["instrument"]
        d = date.fromisoformat(str(item["date"]))
        if instrument not in resources_by_instrument:
            resources_by_instrument[instrument] = _build_replay_resources(cfg, instrument)
        try:
            _run_add(
                cfg, paths, manager, instrument, d, *resources_by_instrument[instrument],
                no_review=True,
            )
        except BenchmarkLabError as e:
            click.echo(f"Skipped {session_id_for(instrument, d)}: {e}", err=True)
            continue
        count += 1
        click.echo(f"Draft written for {session_id_for(instrument, d)}.")
    click.echo(f"{count} draft session(s) written.")


@cli.command()
@click.argument("session_id")
@click.pass_context
def review(ctx: click.Context, session_id: str) -> None:
    """Open a session's ground truth in ``$EDITOR``; commits it if the
    edit lands on ``reviewed``."""
    cfg = ctx.obj["config"]
    paths = ctx.obj["paths"]
    manager = ctx.obj["manager"]
    instrument, _session_date = parse_session_id(session_id)

    try:
        asset_profile, *_rest = _build_replay_resources(cfg, instrument)
        gt = review_session(
            session_id,
            paths=paths,
            manager=manager,
            asset_profile=asset_profile,
            added_by=_current_user(),
            mre_version=_package_version("mre"),
            mie_version=_package_version("mie"),
            assistant_version=cfg.assistant.version,
        )
    except BenchmarkLabError as e:
        _fail(str(e))
        return

    if gt.status.value == "reviewed":
        click.echo(f"{session_id} committed (CURATED).")
    else:
        click.echo(f"{session_id} still draft_needs_review.")


# ---------------------------------------------------------------------------
# validate / list / show / stats
# ---------------------------------------------------------------------------


@cli.command()
@click.argument("session_id", required=False)
@click.pass_context
def validate(ctx: click.Context, session_id: str | None) -> None:
    """Schema + consistency validation for one session, or the whole
    dataset. Non-zero exit on any failure."""
    manager: BenchmarkManager = ctx.obj["manager"]
    if session_id:
        errors = manager.validate_session(session_id)
        results = {session_id: errors} if errors else {}
    else:
        results = manager.validate_all()

    if not results:
        click.echo("OK: no validation errors.")
        return
    for sid, errs in results.items():
        click.echo(f"{sid}:")
        for e in errs:
            click.echo(f"  - {e}")
    sys.exit(1)


@cli.command("list")
@click.option("--category", default=None)
@click.option("--status", "gt_status", default=None, help="ground truth status")
@click.option("--difficulty", default=None)
@click.option("--benchmark-status", "bm_status", default=None)
@click.pass_context
def list_cmd(
    ctx: click.Context,
    category: str | None,
    gt_status: str | None,
    difficulty: str | None,
    bm_status: str | None,
) -> None:
    """Table of sessions in the index, optionally filtered."""
    manager: BenchmarkManager = ctx.obj["manager"]
    rows = manager.reindex().sessions
    if category:
        rows = [r for r in rows if category in r.categories]
    if gt_status:
        rows = [r for r in rows if r.ground_truth_status.value == gt_status]
    if difficulty:
        rows = [r for r in rows if r.difficulty.value == difficulty.upper()]
    if bm_status:
        rows = [r for r in rows if r.benchmark_status.value == bm_status.upper()]

    if not rows:
        click.echo("No matching sessions.")
        return
    click.echo(f"{'SESSION_ID':<24}{'DIFFICULTY':<12}{'STATUS':<12}{'REV':<5}CATEGORIES")
    for r in rows:
        click.echo(
            f"{r.session_id:<24}{r.difficulty.value:<12}{r.benchmark_status.value:<12}"
            f"{r.revision:<5}{','.join(r.categories)}"
        )


@cli.command()
@click.argument("session_id")
@click.pass_context
def show(ctx: click.Context, session_id: str) -> None:
    """Pretty-print metadata, ground truth, validation, and knowledge
    summary for one session."""
    manager: BenchmarkManager = ctx.obj["manager"]
    try:
        ground_truth = manager.read_ground_truth(session_id)
    except BenchmarkLabError as e:
        _fail(str(e))
        return

    metadata = manager.read_metadata(session_id)
    validation = manager.read_validation(session_id)
    knowledge = manager.read_replay_knowledge(session_id)

    click.echo(f"== {session_id} ==")
    if metadata is not None:
        click.echo(f"benchmark_status: {metadata.benchmark_status.value}")
        click.echo(f"categories: {', '.join(metadata.categories)}")
        click.echo(f"added_by: {metadata.added_by} at {metadata.added_at}")
    else:
        click.echo("(not committed -- draft only)")
    click.echo(
        f"ground_truth status: {ground_truth.status.value} (revision {ground_truth.revision})"
    )
    click.echo(
        f"market_type: {ground_truth.market_type.value}  difficulty: {ground_truth.difficulty.value}"
    )
    if validation is not None:
        click.echo(f"validated: {validation.validated}")
    if knowledge is not None:
        click.echo(f"knowledge.market_summary: {knowledge.get('market_summary')}")


@cli.command()
@click.pass_context
def stats(ctx: click.Context) -> None:
    """Dataset composition: counts by category, difficulty, review
    status, and benchmark status."""
    manager: BenchmarkManager = ctx.obj["manager"]
    index = manager.reindex()
    by_category = Counter(c for r in index.sessions for c in r.categories)
    by_difficulty = Counter(r.difficulty.value for r in index.sessions)
    by_gt_status = Counter(r.ground_truth_status.value for r in index.sessions)
    by_bm_status = Counter(r.benchmark_status.value for r in index.sessions)

    click.echo(f"Total sessions: {index.total_sessions}")
    click.echo(f"By category: {dict(by_category)}")
    click.echo(f"By difficulty: {dict(by_difficulty)}")
    click.echo(f"By ground truth status: {dict(by_gt_status)}")
    click.echo(f"By benchmark status: {dict(by_bm_status)}")


# ---------------------------------------------------------------------------
# lock / unlock / deprecate / remove / reindex
# ---------------------------------------------------------------------------


@cli.command()
@click.argument("session_id")
@click.pass_context
def lock(ctx: click.Context, session_id: str) -> None:
    manager: BenchmarkManager = ctx.obj["manager"]
    try:
        manager.lock(session_id)
    except BenchmarkLabError as e:
        _fail(str(e))
        return
    click.echo(f"{session_id} LOCKED.")


@cli.command()
@click.argument("session_id")
@click.option("--reason", required=True)
@click.pass_context
def unlock(ctx: click.Context, session_id: str, reason: str) -> None:
    manager: BenchmarkManager = ctx.obj["manager"]
    try:
        manager.unlock(session_id, reason=reason)
    except BenchmarkLabError as e:
        _fail(str(e))
        return
    click.echo(f"{session_id} unlocked -> CURATED.")


@cli.command()
@click.argument("session_id")
@click.option("--reason", required=True)
@click.pass_context
def deprecate(ctx: click.Context, session_id: str, reason: str) -> None:
    manager: BenchmarkManager = ctx.obj["manager"]
    try:
        manager.deprecate(session_id, reason=reason)
    except BenchmarkLabError as e:
        _fail(str(e))
        return
    click.echo(f"{session_id} DEPRECATED.")


@cli.command()
@click.argument("session_id")
@click.option("--confirm", is_flag=True, default=False)
@click.pass_context
def remove(ctx: click.Context, session_id: str, confirm: bool) -> None:
    if not confirm:
        _fail("refusing to remove without --confirm")
        return
    manager: BenchmarkManager = ctx.obj["manager"]
    try:
        manager.remove(session_id)
    except BenchmarkLabError as e:
        _fail(str(e))
        return
    click.echo(f"{session_id} removed.")


@cli.command()
@click.pass_context
def reindex(ctx: click.Context) -> None:
    """Rebuild index.yaml from scratch by scanning sessions/."""
    manager: BenchmarkManager = ctx.obj["manager"]
    index = manager.reindex()
    click.echo(f"Reindexed: {index.total_sessions} session(s).")


if __name__ == "__main__":
    cli()
