"""M0 acceptance: ``ReplayClock`` is deterministic and monotonic."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from mre import ReplayClock


def test_replay_now_none_before_advance() -> None:
    clock = ReplayClock()
    assert clock.replay_now() is None


def test_advance_to_sets_cursor() -> None:
    clock = ReplayClock()
    t = datetime(2026, 1, 7, 10, 0, tzinfo=timezone.utc)
    clock.advance_to(t)
    assert clock.replay_now() == t


def test_advance_to_forward_ok() -> None:
    clock = ReplayClock(initial_replay_time=datetime(2026, 1, 7, 10, 0, tzinfo=timezone.utc))
    clock.advance_to(datetime(2026, 1, 7, 10, 5, tzinfo=timezone.utc))
    assert clock.replay_now() == datetime(2026, 1, 7, 10, 5, tzinfo=timezone.utc)


def test_advance_to_backward_raises() -> None:
    clock = ReplayClock(initial_replay_time=datetime(2026, 1, 7, 10, 0, tzinfo=timezone.utc))
    with pytest.raises(ValueError, match="cannot move backwards"):
        clock.advance_to(datetime(2026, 1, 7, 9, 55, tzinfo=timezone.utc))


def test_reset_clears_cursor() -> None:
    clock = ReplayClock(initial_replay_time=datetime(2026, 1, 7, 10, 0, tzinfo=timezone.utc))
    clock.reset()
    assert clock.replay_now() is None


def test_reset_to_earlier_time_ok() -> None:
    """Reset skips the monotonic guard on purpose — a new run may rewind."""
    clock = ReplayClock(initial_replay_time=datetime(2026, 1, 7, 10, 0, tzinfo=timezone.utc))
    earlier = datetime(2026, 1, 6, 10, 0, tzinfo=timezone.utc)
    clock.reset(earlier)
    assert clock.replay_now() == earlier


def test_real_now_is_utc_aware() -> None:
    clock = ReplayClock()
    now = clock.real_now()
    assert now.tzinfo is not None
    assert now.utcoffset().total_seconds() == 0.0


def test_monotonic_ns_is_monotonic() -> None:
    clock = ReplayClock()
    a = clock.monotonic_ns()
    b = clock.monotonic_ns()
    assert b >= a


def test_stopwatch_records_elapsed_us() -> None:
    clock = ReplayClock()
    with clock.stopwatch() as sw:
        # do minimal work — elapsed_us just needs to be non-negative
        _ = sum(range(1000))
    assert sw.elapsed_us >= 0


def test_stopwatch_elapsed_before_stop_raises() -> None:
    clock = ReplayClock()
    sw_holder: list = []
    with clock.stopwatch() as sw:
        sw_holder.append(sw)
        with pytest.raises(ValueError, match="has not stopped"):
            _ = sw.elapsed_us
    # After the block, elapsed_us works.
    assert sw_holder[0].elapsed_us >= 0
