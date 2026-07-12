"""``ReplayManifest`` builder (§9.6).

Deterministic-by-construction: every field is either a fixed constant or a
hash of a well-defined input. ``created_at`` comes from ``ReplayClock.real_now()``
(the only permitted wall-clock read in the whole engine outside ``clock.py``).

Six months from now, given a manifest, you can point at the exact code,
config, and DB that produced any replay.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform as _platform
import sys
from pathlib import Path
from typing import Any

from .clock import ReplayClock
from .contracts import ReplayConfig, ReplayManifest

ENGINE_VERSION = "0.1.0"                       # bump on every MRE release
FEATURE_BUILDER_VERSION = "0.1.0"              # bump when Feature Builder logic changes


def build_manifest(
    *,
    config: ReplayConfig,
    database_path: Path,
    clock: ReplayClock,
    strategies_config_path: Path | None = None,
) -> ReplayManifest:
    """Assemble a ``ReplayManifest`` for a run about to start.

    Hashes:
    - ``config_hash``: sha256 of ``config`` JSON with ``sort_keys=True``.
    - ``database_hash``: sha256 of the DB file bytes (streamed).
    - ``strategies_config_hash``: sha256 of the strategies YAML bytes if
      provided; ``None`` when the caller isn't using a strategies config.

    ``git_commit`` is read from the ``GIT_COMMIT`` env var if present so CI
    can stamp it; otherwise ``None`` (never a wall-clock-tainted value).
    """
    mie_version = _detect_mie_version()

    return ReplayManifest(
        replay_id=config.replay_id,
        created_at=clock.real_now(),
        engine_version=ENGINE_VERSION,
        mie_version=mie_version,
        feature_builder_version=FEATURE_BUILDER_VERSION,
        config_hash=_sha256_json(config.model_dump(mode="json")),
        database_hash=_sha256_file(database_path),
        strategies_config_hash=(
            _sha256_file(strategies_config_path)
            if strategies_config_path is not None
            else None
        ),
        git_commit=os.environ.get("GIT_COMMIT"),
        python_version=sys.version.split(" ", 1)[0],
        platform=_platform.platform(terse=True),
    )


def _sha256_json(payload: dict[str, Any]) -> str:
    """Deterministic JSON hash. Never call this without ``sort_keys=True``."""
    blob = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _sha256_file(path: Path) -> str:
    """Stream a file into sha256. Handles multi-GB DB files without loading."""
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _detect_mie_version() -> str:
    """Best-effort MIE version resolution.

    ``mie.__version__`` is the source of truth; if the package didn't export
    one for some reason, fall back to the pip-visible metadata. Empty string
    would break the manifest field's ``min_length=1``, so we return
    ``"unknown"`` rather than raising — the config hash + git commit still
    let you reconstruct the code path.
    """
    try:
        import mie

        version = getattr(mie, "__version__", "")
        if version:
            return version
    except ImportError:
        pass
    try:
        from importlib.metadata import version as _pkg_version

        return _pkg_version("mie") or "unknown"
    except Exception:
        return "unknown"


__all__ = ["build_manifest", "ENGINE_VERSION", "FEATURE_BUILDER_VERSION"]
