"""Layer 2 — Trend analyzer.

Reads ``hourly.adx`` (+ optional ``hourly.adx_slope``) and classifies
``TrendStrength``. Thresholds come from ``config.trend``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..contracts import TrendStrength
from .base import AnalyzerContext, LayerResult

if TYPE_CHECKING:
    from ..config import MIEConfig
    from ..feature_store.protocol import MarketFeatureStore


_ADX_KEY = "hourly.adx"
_ADX_SLOPE_KEY = "hourly.adx_slope"


class RuleTrendAnalyzer:
    """ADX → ``STRONG`` / ``WEAK`` / ``SIDEWAYS`` against configured thresholds."""

    def analyze(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,  # noqa: ARG002 - unused by v1 rule impl
    ) -> LayerResult:
        cfg = config.trend
        reasons: list[str] = []
        warnings: list[str] = []
        # Both keys are always consulted (via ``get``, which returns ``None``
        # for missing keys but still counts as a read). Declaration stays
        # stable regardless of what the store actually holds.
        features_read = [_ADX_KEY, _ADX_SLOPE_KEY]

        adx = store.get(_ADX_KEY)
        slope = store.get(_ADX_SLOPE_KEY)
        slope_val = float(slope) if slope is not None else None
        contributions: dict[str, float] = {}
        if slope_val is not None:
            contributions["adx_slope"] = slope_val

        if adx is None:
            warnings.append(f"{_ADX_KEY!r} missing; defaulting to SIDEWAYS")
            return LayerResult(
                value=TrendStrength.SIDEWAYS,
                reasons=reasons,
                warnings=warnings,
                features_read=features_read,
                contributions=contributions,
            )

        adx_val = float(adx)
        contributions["adx"] = adx_val

        if adx_val >= cfg.adx_strong:
            reasons.append(
                f"hourly ADX {adx_val:.1f} >= adx_strong ({cfg.adx_strong:.1f}) — STRONG"
            )
            _append_slope_reason(reasons, slope_val)
            return LayerResult(
                value=TrendStrength.STRONG,
                reasons=reasons,
                warnings=warnings,
                features_read=features_read,
                contributions=contributions,
            )

        if adx_val >= cfg.adx_weak:
            reasons.append(
                f"hourly ADX {adx_val:.1f} in [{cfg.adx_weak:.1f}, {cfg.adx_strong:.1f}) — WEAK"
            )
            _append_slope_reason(reasons, slope_val)
            return LayerResult(
                value=TrendStrength.WEAK,
                reasons=reasons,
                warnings=warnings,
                features_read=features_read,
                contributions=contributions,
            )

        reasons.append(
            f"hourly ADX {adx_val:.1f} < adx_weak ({cfg.adx_weak:.1f}) — SIDEWAYS"
        )
        _append_slope_reason(reasons, slope_val)
        return LayerResult(
            value=TrendStrength.SIDEWAYS,
            reasons=reasons,
            warnings=warnings,
            features_read=features_read,
            contributions=contributions,
        )


def _append_slope_reason(reasons: list[str], slope: float | None) -> None:
    if slope is not None:
        reasons.append(f"adx_slope = {slope:+.2f}")


__all__ = ["RuleTrendAnalyzer"]
