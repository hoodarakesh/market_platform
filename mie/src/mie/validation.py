"""Store-shape validation (§5.4).

Contract:

- Raw namespaces present and **frozen** — otherwise ``MIEInputError`` is
  raised. This is a programmer / integration error, not something MIE
  degrades over: an unfrozen raw namespace means the Feature Builder didn't
  complete its contract.
- Minimum series lengths, NaN-in-last-value, and missing required raw keys
  produce a **degraded** ``ValidationReport`` (``degraded=True``). The engine
  short-circuits to a documented degraded ``MarketSnapshot``; validation
  itself never raises for these.
- Pre-open and out-of-session timestamps are handled by ``SessionAnalyzer``,
  not here — they surface as a valid degraded snapshot from the session
  layer, not as a validation failure.

Which raw keys count as "required": the canonical price series per timeframe
(``<tf>.close``). Everything else is optional; missing optional keys simply
return ``None`` from ``store.get()``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pandas as pd

from .errors import MIEInputError
from .feature_store import RAW_NAMESPACES

if TYPE_CHECKING:
    from .config import MIEConfig
    from .feature_store.protocol import MarketFeatureStore


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------


# Canonical timeframes and the min-length attribute in ``WarningsConfig``.
_TIMEFRAME_MIN_ATTR: dict[str, str] = {
    "daily": "short_series_daily",
    "hourly": "short_series_hourly",
    "tf15": "short_series_tf15",
    "tf5": "short_series_tf5",
}

# The one required raw key per timeframe. Everything else is optional.
_REQUIRED_KEY_PER_TIMEFRAME = "close"


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ValidationReport:
    """Result of ``validate_store()``.

    ``degraded=True`` tells the engine to short-circuit to a degraded snapshot.
    ``reasons`` explain the degradation and are threaded into
    ``MarketSnapshot.reasons``. ``warnings`` capture softer issues (e.g. an
    optional external feature is absent).
    """

    degraded: bool
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------


def require_raw_namespaces_frozen(store: MarketFeatureStore) -> None:
    """Raise ``MIEInputError`` if any raw namespace is unfrozen.

    Called first inside ``validate_store``; a stand-alone helper for engine
    tests that want to check the precondition without doing the rest.
    """
    unfrozen = [ns for ns in sorted(RAW_NAMESPACES) if not store.is_frozen(ns)]
    if unfrozen:
        raise MIEInputError(
            "raw namespaces must be frozen before evaluate(): " + ", ".join(unfrozen)
        )


def validate_store(store: MarketFeatureStore, config: MIEConfig) -> ValidationReport:
    """Full store validation. Never raises for data-shape issues (§5.4)."""
    require_raw_namespaces_frozen(store)

    reasons: list[str] = []
    warnings: list[str] = []
    degraded = False

    for tf, attr in _TIMEFRAME_MIN_ATTR.items():
        min_len = getattr(config.warnings, attr)
        key = f"{tf}.{_REQUIRED_KEY_PER_TIMEFRAME}"

        if not store.exists(key):
            reasons.append(f"required raw key {key!r} missing")
            degraded = True
            continue

        series = store.get_series(key, min_len + 1)
        length = len(series)
        if length < min_len:
            reasons.append(
                f"{tf} series too short: {length} < {min_len} (key={key!r})"
            )
            degraded = True
            continue

        last = series.iloc[-1]
        if pd.isna(last):
            reasons.append(f"last value of {key!r} is NaN")
            degraded = True

    return ValidationReport(degraded=degraded, reasons=reasons, warnings=warnings)


__all__ = ["ValidationReport", "validate_store", "require_raw_namespaces_frozen"]
