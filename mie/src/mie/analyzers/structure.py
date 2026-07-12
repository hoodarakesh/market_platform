"""Layer 4 — Structure analyzer.

Uses the recent ``tf15`` close window to classify local ``MarketStructure``.
The window size and range thresholds come from ``config.structure``.

Rules (v1):

- Range% below ``compression_range_pct`` → ``COMPRESSION``.
- Range% above ``expansion_range_pct`` → ``EXPANSION``.
- Otherwise compare the first and second halves of the window:
    - second-half mean strictly higher → ``HH_HL`` (higher highs / higher lows).
    - second-half mean strictly lower  → ``LH_LL``.
    - Neither  →  ``MIXED``.

Distribution / Accumulation / Pullback classifications require broader volume
+ regime signals and land in later milestones; v1 sticks to what a pure close
window can support.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..contracts import MarketStructure
from .base import AnalyzerContext, LayerResult

if TYPE_CHECKING:
    from ..config import MIEConfig
    from ..feature_store.protocol import MarketFeatureStore


_CLOSE_KEY = "tf15.close"


class RuleStructureAnalyzer:
    """Range%-based structural classification over the recent tf15 window."""

    def analyze(
        self,
        store: MarketFeatureStore,
        config: MIEConfig,
        ctx: AnalyzerContext,  # noqa: ARG002 - unused by v1 rule impl
    ) -> LayerResult:
        cfg = config.structure
        reasons: list[str] = []
        warnings: list[str] = []
        features_read = [_CLOSE_KEY]
        contributions: dict[str, float] = {}

        def _result(value: MarketStructure) -> LayerResult:
            return LayerResult(
                value=value,
                reasons=list(reasons),
                warnings=list(warnings),
                features_read=list(features_read),
                contributions=dict(contributions),
            )

        if not store.exists(_CLOSE_KEY):
            warnings.append(f"{_CLOSE_KEY!r} missing; defaulting to MIXED")
            return _result(MarketStructure.MIXED)

        series = store.get_series(_CLOSE_KEY, cfg.swing_lookback)
        if len(series) < cfg.swing_lookback:
            warnings.append(
                f"tf15.close has only {len(series)} bars (< {cfg.swing_lookback}); "
                "defaulting to MIXED"
            )
            return _result(MarketStructure.MIXED)

        window = series.astype(float)
        lo = float(window.min())
        hi = float(window.max())

        if lo <= 0:
            warnings.append(f"non-positive price {lo} in window; defaulting to MIXED")
            return _result(MarketStructure.MIXED)

        range_pct = (hi - lo) / lo * 100.0
        contributions["range_pct"] = range_pct

        if range_pct < cfg.compression_range_pct:
            reasons.append(
                f"tf15 range {range_pct:.2f}% < compression_range_pct "
                f"({cfg.compression_range_pct:.2f}%) — COMPRESSION"
            )
            return _result(MarketStructure.COMPRESSION)

        if range_pct > cfg.expansion_range_pct:
            reasons.append(
                f"tf15 range {range_pct:.2f}% > expansion_range_pct "
                f"({cfg.expansion_range_pct:.2f}%) — EXPANSION"
            )
            return _result(MarketStructure.EXPANSION)

        mid = len(window) // 2
        first_mean = float(window.iloc[:mid].mean())
        second_mean = float(window.iloc[mid:].mean())
        contributions["mid_split_delta"] = second_mean - first_mean

        if second_mean > first_mean:
            reasons.append(
                f"tf15 mid-split {first_mean:.2f} → {second_mean:.2f} rising — HH_HL"
            )
            return _result(MarketStructure.HH_HL)

        if second_mean < first_mean:
            reasons.append(
                f"tf15 mid-split {first_mean:.2f} → {second_mean:.2f} falling — LH_LL"
            )
            return _result(MarketStructure.LH_LL)

        reasons.append(
            f"tf15 mid-split {first_mean:.2f} == {second_mean:.2f} — MIXED"
        )
        return _result(MarketStructure.MIXED)


__all__ = ["RuleStructureAnalyzer"]
