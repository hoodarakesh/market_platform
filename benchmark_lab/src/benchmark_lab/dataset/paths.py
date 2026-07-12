"""``BenchmarkPaths`` — single source of truth for ``market_benchmark/``
filesystem layout (§Directory structure).

Every file access anywhere in ``benchmark_lab`` goes through this. Nothing
else in the package should build a path under the dataset root by hand.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path


def session_id_for(instrument: str, session_date: date) -> str:
    return f"{instrument}-{session_date.isoformat()}"


def parse_session_id(session_id: str) -> tuple[str, date]:
    """Inverse of ``session_id_for``. Instrument names never contain a
    dash, so the last 3 dash-separated segments are always the ISO date."""
    parts = session_id.rsplit("-", 3)
    if len(parts) != 4:
        raise ValueError(f"malformed session_id {session_id!r}")
    instrument, *date_parts = parts
    return instrument, date.fromisoformat("-".join(date_parts))


class BenchmarkPaths:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    @property
    def index_file(self) -> Path:
        return self.root / "index.yaml"

    @property
    def sessions_dir(self) -> Path:
        return self.root / "sessions"

    @property
    def reports_dir(self) -> Path:
        return self.root / "reports"

    @property
    def exports_dir(self) -> Path:
        return self.root / "exports"

    def session_dir(self, session_id: str) -> Path:
        return self.sessions_dir / session_id

    def metadata_file(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "metadata.yaml"

    def ground_truth_file(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "ground_truth.yaml"

    def validation_file(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "validation.yaml"

    def replay_file(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "replay.json"

    def replay_knowledge_file(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "replay_knowledge.json"

    def history_dir(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "history"

    def history_revision_file(self, session_id: str, revision: int) -> Path:
        return self.history_dir(session_id) / f"rev-{revision}.yaml"

    def session_exists(self, session_id: str) -> bool:
        return self.session_dir(session_id).exists()

    def existing_session_ids(self) -> list[str]:
        if not self.sessions_dir.exists():
            return []
        return sorted(p.name for p in self.sessions_dir.iterdir() if p.is_dir())

    def ensure_scaffold(self) -> None:
        """Create root/sessions/reports/exports if missing. Idempotent."""
        self.root.mkdir(parents=True, exist_ok=True)
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir.mkdir(parents=True, exist_ok=True)


__all__ = ["BenchmarkPaths", "session_id_for", "parse_session_id"]
