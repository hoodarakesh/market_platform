"""Timeline diffing (§14). ``ReplayTimeline`` itself lives in ``mre.contracts``."""

from .diff import diff_snapshots

__all__ = ["diff_snapshots"]
