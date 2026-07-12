"""M0 acceptance: StrategyPlugin Protocol works via structural typing."""

from __future__ import annotations

from mie.contracts import MarketSnapshot

from mre import ReplayContext, StrategyPlugin
from mre.contracts import ReplayConfig


class _SpyPlugin:
    """A trivial plugin implementation — no BUY/SELL/ORDER logic here or downstream."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def on_snapshot(
        self,
        snapshot: MarketSnapshot,
        config: ReplayConfig,
        ctx: ReplayContext,
    ) -> None:
        self.calls.append(snapshot.snapshot_id)


def test_spy_plugin_is_a_strategy_plugin() -> None:
    plugin = _SpyPlugin()
    assert isinstance(plugin, StrategyPlugin)


def test_non_plugin_missing_on_snapshot_rejected() -> None:
    class NoHook:
        pass

    assert not isinstance(NoHook(), StrategyPlugin)


def test_public_surface_includes_strategy_plugin() -> None:
    import mre

    assert "StrategyPlugin" in mre.__all__
