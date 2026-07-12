"""Layer 3 — Volatility analyzer.

Reads hourly ATR and reference price, computes ATR as a percent of price, and
classifies against ``config.volatility`` thresholds.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..contracts import Volatility
from .base import AnalyzerContext, LayerResult

if TYPE_CHECKING:
    from ..config import MIEConfig
    from ..feature_store.protocol import MarketFeatureStore


_ATR_KEY = "hourly.atr"
_PRICE_KEY = "hourly.close"


class RuleVolatilityAnalyzer:
    """ATR% vs price → ``LOW`` / ``NORMAL`` / ``HIGH`` / ``EXPLOSIVE``."""

    def analyze(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,  # noqa: ARG002 - unused by v1 rule impl
    ) -> LayerResult:
        cfg = config.volatility
        reasons: list[str] = []
        warnings: list[str] = []
        features_read = [_ATR_KEY, _PRICE_KEY]
        contributions: dict[str, float] = {}

        atr = store.get(_ATR_KEY)
        price = store.get(_PRICE_KEY)

        if atr is None or price is None or float(price) <= 0:
            warnings.append(
                f"cannot compute ATR%: {_ATR_KEY}={atr}, {_PRICE_KEY}={price}; defaulting to NORMAL"
            )
            return LayerResult(
                value=Volatility.NORMAL,
                reasons=reasons,
                warnings=warnings,
                features_read=features_read,
                contributions=contributions,
            )

        atr_pct = float(atr) / float(price) * 100.0
        contributions["atr_pct"] = atr_pct

        if atr_pct < cfg.atr_low_pct:
            level = Volatility.LOW
            band = f"< {cfg.atr_low_pct:.2f}%"
        elif atr_pct < cfg.atr_high_pct:
            level = Volatility.NORMAL
            band = f"[{cfg.atr_low_pct:.2f}%, {cfg.atr_high_pct:.2f}%)"
        elif atr_pct < cfg.atr_explosive_pct:
            level = Volatility.HIGH
            band = f"[{cfg.atr_high_pct:.2f}%, {cfg.atr_explosive_pct:.2f}%)"
        else:
            level = Volatility.EXPLOSIVE
            band = f">= {cfg.atr_explosive_pct:.2f}%"

        reasons.append(f"ATR% = {atr_pct:.2f}% in band {band} — {level.value}")
        return LayerResult(
            value=level,
            reasons=reasons,
            warnings=warnings,
            features_read=features_read,
            contributions=contributions,
        )


__all__ = ["RuleVolatilityAnalyzer"]
