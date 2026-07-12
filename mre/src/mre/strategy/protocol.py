"""``StrategyPlugin`` — DI seam for optional per-candle strategy hooks (§18).

Rules:

- Protocol only. Concrete implementations live in downstream engines, not
  here — MRE never contains strategy logic.
- ``on_snapshot`` sees a completed ``MarketSnapshot`` (post-``evaluate_traced``);
  it may not mutate the store, the snapshot, or the ``ReplayContext``
  outside its own ``metadata`` slot.
- CLAUDE.md rule #4 forbids broker-action tokens in ``src/``. Plugins that
  emit such actions live outside this repo.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from mie.contracts import MarketSnapshot

    from ..context import ReplayContext
    from ..contracts import ReplayConfig


@runtime_checkable
class StrategyPlugin(Protocol):
    """One hook per candle. Called after MIE evaluates but before the next tick.

    Implementations that need setup / teardown may implement optional
    ``on_replay_start`` / ``on_replay_end`` methods; the engine calls them
    when present. Missing hooks are silently skipped (LBYL, not EAFP, to
    avoid masking bugs inside plugin code).
    """

    def on_snapshot(
        self,
        snapshot: MarketSnapshot,
        config: ReplayConfig,
        ctx: ReplayContext,
    ) -> None: ...


__all__ = ["StrategyPlugin"]
