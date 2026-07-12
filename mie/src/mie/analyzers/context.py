"""Layer 1 — Context analyzer.

Reads the ``daily`` timeframe and classifies broad ``MarketBias`` based on
percentage price change over a config-controlled lookback window. Every
threshold comes from ``config.context``; the module contains no numeric
constants.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..contracts import MarketBias
from .base import AnalyzerContext, LayerResult

if TYPE_CHECKING:
    from ..config import MIEConfig
    from ..feature_store.protocol import MarketFeatureStore


_DAILY_CLOSE_KEY = "daily.close"


class RuleContextAnalyzer:
    """Broad bias by daily-close slope over the configured lookback."""

    def analyze(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,  # noqa: ARG002 - unused by v1 rule impl
    ) -> LayerResult:
        cfg = config.context
        reasons: list[str] = []
        warnings: list[str] = []
        features_read = [_DAILY_CLOSE_KEY]
        contributions: dict[str, float] = {}

        if not store.exists(_DAILY_CLOSE_KEY):
            warnings.append(f"{_DAILY_CLOSE_KEY!r} missing; defaulting to NEUTRAL bias")
            return LayerResult(
                value=MarketBias.NEUTRAL,
                reasons=reasons,
                warnings=warnings,
                features_read=features_read,
                contributions=contributions,
            )

        lookback = max(cfg.ema_bull_lookback, cfg.ema_bear_lookback)
        series = store.get_series(_DAILY_CLOSE_KEY, lookback + 1)

        if len(series) < min(cfg.ema_bull_lookback, cfg.ema_bear_lookback) + 1:
            warnings.append(
                f"daily.close has only {len(series)} bars; defaulting to NEUTRAL bias"
            )
            return LayerResult(
                value=MarketBias.NEUTRAL,
                reasons=reasons,
                warnings=warnings,
                features_read=features_read,
                contributions=contributions,
            )

        last = float(series.iloc[-1])

        bull_slope_pct = _slope_pct(series, cfg.ema_bull_lookback)
        bear_slope_pct = _slope_pct(series, cfg.ema_bear_lookback)

        # Contributions carry the actual slope values so downstream trace
        # tooling can attribute confidence movement back to "daily slope moved".
        if bull_slope_pct is not None:
            contributions["daily_slope_bull_pct"] = bull_slope_pct
        if bear_slope_pct is not None:
            contributions["daily_slope_bear_pct"] = bear_slope_pct

        min_slope = cfg.bias_min_slope_pct

        if bull_slope_pct is not None and bull_slope_pct >= min_slope:
            reasons.append(
                f"daily slope over {cfg.ema_bull_lookback} bars is "
                f"{bull_slope_pct:.2f}% (>= {min_slope:.2f}%) — BULLISH"
            )
            return LayerResult(
                value=MarketBias.BULLISH,
                reasons=reasons,
                warnings=warnings,
                features_read=features_read,
                contributions=contributions,
            )

        if bear_slope_pct is not None and bear_slope_pct <= -min_slope:
            reasons.append(
                f"daily slope over {cfg.ema_bear_lookback} bars is "
                f"{bear_slope_pct:.2f}% (<= -{min_slope:.2f}%) — BEARISH"
            )
            return LayerResult(
                value=MarketBias.BEARISH,
                reasons=reasons,
                warnings=warnings,
                features_read=features_read,
                contributions=contributions,
            )

        reasons.append(
            f"daily slope {bull_slope_pct:.2f}% within +/- {min_slope:.2f}% band "
            f"(last close {last:.2f}) — NEUTRAL"
        )
        return LayerResult(
            value=MarketBias.NEUTRAL,
            reasons=reasons,
            warnings=warnings,
            features_read=features_read,
            contributions=contributions,
        )


def _slope_pct(series, lookback: int) -> float | None:
    """Percent change from ``series[-lookback]`` to ``series[-1]``.

    ``None`` when the series is too short or the anchor value is non-positive
    (avoids division blow-ups without swallowing the degradation silently).
    """
    if lookback <= 0 or len(series) <= lookback:
        return None
    anchor = float(series.iloc[-1 - lookback])
    latest = float(series.iloc[-1])
    if anchor <= 0:
        return None
    return (latest - anchor) / anchor * 100.0


__all__ = ["RuleContextAnalyzer"]
