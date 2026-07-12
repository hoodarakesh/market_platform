"""``ReplayClock`` — the SOLE time source for MRE.

Every other module in ``src/mre/`` gets its current-time answer here. This is
enforced by a CI grep guard (see ``tests/unit/test_wall_clock_guard.py``).
The rule exists to guarantee determinism: two replays over the same DB with
the same config must produce byte-identical output, and that's only true if
no non-deterministic timestamp sneaks in.

Two clock modes:

1. **Replay time** — a monotonic cursor advanced explicitly by
   ``advance_to(t)``. This is what analyzers, health, and knowledge see when
   they ask "what time is it?" during a replay.
2. **Real time** — the *only* place ``time.monotonic_ns`` and
   ``datetime.now`` are called. Used exclusively for benchmarking (wall
   duration, per-stage timings) and for the ``created_at`` field on the
   ``ReplayManifest``. Real-time reads never influence snapshot content.

The distinction is important: ``ReplayClock.replay_now()`` is deterministic;
``ReplayClock.real_now()`` is not, and callers must document which they need.
"""

from __future__ import annotations

import time as _wall_time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone


class ReplayClock:
    """Deterministic time cursor + carefully-scoped access to real time."""

    def __init__(self, initial_replay_time: datetime | None = None) -> None:
        self._replay_now: datetime | None = initial_replay_time

    # ------------------------------------------------------------------
    # Replay time — deterministic cursor
    # ------------------------------------------------------------------

    def replay_now(self) -> datetime | None:
        """Current *replay* time. ``None`` before the first ``advance_to``."""
        return self._replay_now

    def advance_to(self, t: datetime) -> None:
        """Move the replay cursor forward. Rewinding is a bug (raises)."""
        if self._replay_now is not None and t < self._replay_now:
            raise ValueError(
                f"replay clock cannot move backwards: current={self._replay_now}, target={t}"
            )
        self._replay_now = t

    def reset(self, t: datetime | None = None) -> None:
        """Reset the replay cursor. Used by ``ReplayEngine.reset()``."""
        self._replay_now = t

    # ------------------------------------------------------------------
    # Real time — benchmarking + manifest only
    # ------------------------------------------------------------------

    def real_now(self) -> datetime:
        """Wall-clock ``datetime`` in UTC. **Do not** feed into snapshots.

        Only ``ReplayManifest.created_at`` and ``ReplayBenchmarks.wall_duration_ms``
        may consume this. Everything else uses ``replay_now``.
        """
        return datetime.now(tz=timezone.utc)

    def monotonic_ns(self) -> int:
        """Monotonic nanoseconds for measuring elapsed time.

        The only ``time.monotonic_ns`` call in ``src/mre/``. Wrap a stage in
        ``with clock.stopwatch()`` to record elapsed_us cleanly.
        """
        return _wall_time.monotonic_ns()

    @contextmanager
    def stopwatch(self) -> Iterator[Stopwatch]:
        """Time a block; yields a ``Stopwatch`` whose ``elapsed_us`` fills in
        after the block exits.
        """
        sw = Stopwatch(start_ns=self.monotonic_ns())
        try:
            yield sw
        finally:
            sw.stop_ns = self.monotonic_ns()


class Stopwatch:
    """Records start/stop monotonic timestamps. Read ``elapsed_us`` after stop."""

    __slots__ = ("start_ns", "stop_ns")

    def __init__(self, start_ns: int) -> None:
        self.start_ns: int = start_ns
        self.stop_ns: int | None = None

    @property
    def elapsed_us(self) -> int:
        if self.stop_ns is None:
            raise ValueError("stopwatch has not stopped yet")
        return max(0, (self.stop_ns - self.start_ns) // 1_000)


__all__ = ["ReplayClock", "Stopwatch"]
