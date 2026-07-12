"""``BookmarkStore`` — named points in replay time (§11).

Placing a bookmark never touches ``ReplayTimeline`` — no event is appended,
no field on any replayed ``MarketSnapshot``/``ReplayResult`` changes. That is
what makes "two runs with identical config produce identical timelines
regardless of bookmarks placed during either" true by construction rather
than by a special-cased equality rule: bookmarks live entirely outside the
timeline, in this store (and optionally on disk).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from ..contracts import Bookmark
from ..errors import BookmarkError


class BookmarkStore:
    """In-memory bookmark registry, optionally persisted to a JSON file."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._by_label: dict[str, Bookmark] = {}
        if path is not None and path.exists():
            self._load()

    def add(self, bookmark: Bookmark) -> None:
        if bookmark.label in self._by_label:
            raise BookmarkError(f"bookmark label {bookmark.label!r} already exists")
        self._by_label[bookmark.label] = bookmark
        if self._path is not None:
            self._save()

    def get(self, label: str) -> Bookmark:
        try:
            return self._by_label[label]
        except KeyError:
            raise BookmarkError(f"no bookmark named {label!r}") from None

    def at(self, timestamp: datetime) -> Bookmark | None:
        for bm in self._by_label.values():
            if bm.timestamp == timestamp:
                return bm
        return None

    def all(self) -> list[Bookmark]:
        return sorted(self._by_label.values(), key=lambda b: b.timestamp)

    def _save(self) -> None:
        path = self._path
        if path is None:  # pragma: no cover - only called when path is set
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = [b.model_dump(mode="json") for b in self._by_label.values()]
        path.write_text(json.dumps(payload, indent=2, sort_keys=True))

    def _load(self) -> None:
        path = self._path
        if path is None:  # pragma: no cover - only called when path is set
            return
        payload = json.loads(path.read_text())
        for entry in payload:
            bm = Bookmark.model_validate(entry)
            self._by_label[bm.label] = bm


__all__ = ["BookmarkStore"]
