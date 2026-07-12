"""Layer 1.5 — Session analyzer.

Resolves ``SessionPhase`` from the current wall-clock time against
``config.session.phases``, flags expiry days from ``config.session.expiry_weekday``,
and writes derived features under the ``session.*`` namespace (the only writes
MIE performs inside ``evaluate()``).

Phase boundaries live entirely in config. This module contains no time
literals — start/end times come from ``SessionWindow`` values loaded from
``mie_default.yaml``.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from ..contracts import SessionPhase
from ..feature_store import NamespaceOwner
from .base import AnalyzerContext, LayerResult

if TYPE_CHECKING:
    from ..config import MIEConfig, SessionWindow
    from ..feature_store.protocol import MarketFeatureStore


_WEEKDAY_INDEX: dict[str, int] = {
    "MONDAY": 0,
    "TUESDAY": 1,
    "WEDNESDAY": 2,
    "THURSDAY": 3,
    "FRIDAY": 4,
    "SATURDAY": 5,
    "SUNDAY": 6,
}

_MINUTES_PER_HOUR = 60


class RuleSessionAnalyzer:
    """Wall-clock → ``SessionPhase`` using config-driven phase windows.

    Writes ``session.phase``, ``session.minutes_since_open``, and
    ``session.is_expiry_day`` to the store under the ``MIE_SESSION`` writer
    role. If either the timestamp or the asset profile is missing from
    ``ctx``, degrades to ``POST_CLOSE`` with a warning rather than raising —
    Session is not the layer that gets to abort ``evaluate()``.
    """

    def analyze(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,
    ) -> LayerResult:
        reasons: list[str] = []
        warnings: list[str] = []

        if ctx.timestamp is None or ctx.asset is None:
            warnings.append(
                "session analyzer received no timestamp/asset; defaulting to POST_CLOSE"
            )
            phase = SessionPhase.POST_CLOSE
            minutes_since_open = 0
            is_expiry = False
            self._publish(store, phase, minutes_since_open, is_expiry)
            return LayerResult(
                value=phase,
                reasons=reasons,
                warnings=warnings,
                # Session reads from ctx.timestamp / ctx.asset, never the store.
                features_read=[],
            )

        local_dt = _to_local(ctx.timestamp, ctx.asset.timezone)
        local_time = local_dt.time()
        local_date = local_dt.date()

        is_expiry = _is_expiry_day(local_date, config.session.expiry_weekday)

        phase = _resolve_phase(local_time, config.session.phases)
        if is_expiry and phase not in {SessionPhase.PRE_OPEN, SessionPhase.POST_CLOSE}:
            reasons.append(
                f"{local_date.isoformat()} is an expiry day; overriding "
                f"{phase.value} → {SessionPhase.EXPIRY.value}"
            )
            phase = SessionPhase.EXPIRY

        minutes_since_open = _minutes_since(local_time, ctx.asset.session_open)

        reasons.append(
            f"local time {local_time.isoformat(timespec='minutes')} → "
            f"{phase.value} (minutes since open: {minutes_since_open})"
        )

        self._publish(store, phase, minutes_since_open, is_expiry)
        return LayerResult(
            value=phase,
            reasons=reasons,
            warnings=warnings,
            features_read=[],
            contributions={"minutes_since_open": float(minutes_since_open)},
        )

    def _publish(
        self,
        store: MarketFeatureStore,
        phase: SessionPhase,
        minutes_since_open: int,
        is_expiry: bool,
    ) -> None:
        with store.as_writer(NamespaceOwner.MIE_SESSION):
            store.set_many(
                {
                    "session.phase": phase.value,
                    "session.minutes_since_open": minutes_since_open,
                    "session.is_expiry_day": is_expiry,
                }
            )


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _to_local(ts: datetime, tz_name: str) -> datetime:
    """Convert ``ts`` to the asset's local timezone.

    Naive timestamps are assumed to already be local; aware timestamps are
    converted. Never raises — an unknown timezone name falls back to the
    provided datetime unchanged so a config typo doesn't blow up evaluate().
    """
    if ts.tzinfo is None:
        return ts
    try:
        return ts.astimezone(ZoneInfo(tz_name))
    except Exception:
        return ts


def _resolve_phase(now: time, phases: dict[str, SessionWindow]) -> SessionPhase:
    """Return the first configured phase whose window contains ``now``.

    Windows are half-open ``[start, end)``. If nothing matches, falls back to
    ``POST_CLOSE`` — never raises.
    """
    for name, window in phases.items():
        if window.start <= now < window.end:
            try:
                return SessionPhase(name)
            except ValueError:
                continue
    return SessionPhase.POST_CLOSE


def _is_expiry_day(d: date, expiry_weekday: str | None) -> bool:
    if not expiry_weekday:
        return False
    idx = _WEEKDAY_INDEX.get(expiry_weekday.upper())
    if idx is None:
        return False
    return d.weekday() == idx


def _minutes_since(now: time, open_time: time) -> int:
    now_min = now.hour * _MINUTES_PER_HOUR + now.minute
    open_min = open_time.hour * _MINUTES_PER_HOUR + open_time.minute
    return max(now_min - open_min, 0)


__all__ = ["RuleSessionAnalyzer"]
