"""``Clock`` — the sole wall-clock access point in ``benchmark_lab``.

No ``datetime.now()`` / ``datetime.utcnow()`` / ``time.time()`` anywhere
else in ``src/benchmark_lab/`` — CI greps for it. Every timestamp the CLI
writes (``added_at``, ``_reviewed_at``, ``index.yaml``'s ``last_updated``,
...) goes through this so it can be stubbed in tests.
"""

from __future__ import annotations

from datetime import datetime, timezone


class Clock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


__all__ = ["Clock"]
