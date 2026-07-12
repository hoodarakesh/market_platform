"""``ReplayComparison`` — compare two replay runs for MIE tuning (§15).

``ReplayResult.equals_ignoring_timing`` answers "are these two runs of the
*same* config the same output" (they must be, or determinism is broken).
``ReplayComparison`` answers the opposite question — same session, a
*different* MIE config or analyzer swap — "where, and how much, did they
diverge."

Alignment: "same_session" only when both runs cover the same instrument on
the same session date — the only case where pairing snapshots by timestamp
is meaningful. Metrics that need clock alignment (``trend_detection_delay``,
``divergence_points``) return ``None`` / ``[]`` outside that case; count and
rate metrics (``regime_stability_delta``, ...) still compute regardless,
since they don't depend on time alignment.

All "delta" metrics are ``b - a``: ``a`` is the baseline/control run, ``b``
is the variant being evaluated against it.

Deterministic: both runs' data is already-computed, frozen ``ReplayResult``
content, so every metric here is a pure function of that content — two
comparisons of the same (a, b) pair always produce identical output.
"""

from __future__ import annotations

import csv
import html as html_lib
import json
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from mie.contracts import MarketRegime

from ..config import CompareConfig
from ..contracts import ComparisonSummary
from ..timeline.diff import diff_snapshots

if TYPE_CHECKING:
    from datetime import timedelta

    from ..config import DiffConfig
    from ..contracts import ReplayResult, SnapshotDiff

Alignment = Literal["same_session", "same_instrument_diff_day", "diff_instrument"]

_TREND_REGIMES = frozenset({MarketRegime.TREND_UP, MarketRegime.TREND_DOWN})


class ReplayComparison:
    """Compares replay ``a`` (baseline) against ``b`` (variant)."""

    def __init__(
        self,
        a: ReplayResult,
        b: ReplayResult,
        compare_config: CompareConfig | None = None,
        diff_config: DiffConfig | None = None,
    ) -> None:
        self.a = a
        self.b = b
        self._config = compare_config or CompareConfig()
        self._diff_config = diff_config

    def alignment(self) -> Alignment:
        if self.a.config.instrument != self.b.config.instrument:
            return "diff_instrument"
        if self.a.config.session_date == self.b.config.session_date:
            return "same_session"
        return "same_instrument_diff_day"

    # ------------------------------------------------------------------
    # Metrics
    # ------------------------------------------------------------------

    def trend_detection_delay(self) -> timedelta | None:
        """First TREND_UP/TREND_DOWN candle time, B minus A. ``None`` unless
        both runs share a session (see module docstring) and both actually
        detected a trend."""
        if self.alignment() != "same_session":
            return None
        a_t = _first_trend_time(self.a)
        b_t = _first_trend_time(self.b)
        if a_t is None or b_t is None:
            return None
        return b_t - a_t

    def regime_stability_delta(self) -> float:
        return float(
            len(self.b.timeline.regime_changes()) - len(self.a.timeline.regime_changes())
        )

    def confidence_stats_delta(self) -> dict[str, float]:
        return {
            "avg_confidence": self.b.summary.avg_confidence - self.a.summary.avg_confidence,
            "max_confidence": float(
                self.b.summary.max_confidence - self.a.summary.max_confidence
            ),
            "min_confidence": float(
                self.b.summary.min_confidence - self.a.summary.min_confidence
            ),
        }

    def quality_stats_delta(self) -> dict[str, float]:
        return {"avg_quality": self.b.summary.avg_quality - self.a.summary.avg_quality}

    def strategy_ranking_delta(self) -> dict[str, float]:
        """Per-strategy share-of-candles delta (top pick per candle)."""
        a_shares = _strategy_shares(self.a)
        b_shares = _strategy_shares(self.b)
        keys = set(a_shares) | set(b_shares)
        return {k: b_shares.get(k, 0.0) - a_shares.get(k, 0.0) for k in sorted(keys)}

    def transition_rate_delta(self) -> float:
        """Delta in the share of candles with a detected regime transition."""
        return _transition_rate(self.b) - _transition_rate(self.a)

    # ------------------------------------------------------------------
    # Drill-down
    # ------------------------------------------------------------------

    def divergence_points(self, min_severity: int = 20) -> list[SnapshotDiff]:
        """Per-candle diffs at timestamps both runs share, filtered to
        those scoring at least ``min_severity`` (see ``_severity``).

        Only meaningful under "same_session" alignment — pairing by
        timestamp across different dates never matches anything, so other
        alignments return an empty list without doing the work.
        """
        if self.alignment() != "same_session":
            return []
        diff_kwargs = (
            {
                "material_change_relative_pct": self._diff_config.material_change_relative_pct,
                "material_change_absolute": self._diff_config.material_change_absolute,
            }
            if self._diff_config is not None
            else {}
        )
        points: list[SnapshotDiff] = []
        b_index = {s.timestamp: i for i, s in enumerate(self.b.timeline.snapshots)}
        for i, a_snap in enumerate(self.a.timeline.snapshots):
            j = b_index.get(a_snap.timestamp)
            if j is None:
                continue
            b_snap = self.b.timeline.snapshots[j]
            a_trace = self.a.timeline.traces[i] if self.a.timeline.traces else None
            b_trace = self.b.timeline.traces[j] if self.b.timeline.traces else None
            diff = diff_snapshots(a_snap, b_snap, a_trace, b_trace, **diff_kwargs)
            if _severity(diff, self._config) >= min_severity:
                points.append(diff)
        return points

    def summary(self) -> ComparisonSummary:
        delay = self.trend_detection_delay()
        return ComparisonSummary(
            replay_id_a=self.a.manifest.replay_id,
            replay_id_b=self.b.manifest.replay_id,
            instrument_a=self.a.config.instrument,
            instrument_b=self.b.config.instrument,
            session_date_a=self.a.config.session_date,
            session_date_b=self.b.config.session_date,
            alignment=self.alignment(),
            trend_detection_delay_seconds=(delay.total_seconds() if delay is not None else None),
            regime_stability_delta=self.regime_stability_delta(),
            confidence_stats_delta=self.confidence_stats_delta(),
            quality_stats_delta=self.quality_stats_delta(),
            strategy_ranking_delta=self.strategy_ranking_delta(),
            transition_rate_delta=self.transition_rate_delta(),
            divergence_point_count=len(self.divergence_points()),
            total_candles_compared=min(
                len(self.a.timeline.snapshots), len(self.b.timeline.snapshots)
            ),
        )

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def export(self, path: str | Path, fmt: Literal["json", "csv", "html"] = "json") -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if fmt == "json":
            _export_json(self, path)
        elif fmt == "csv":
            _export_csv(self, path)
        elif fmt == "html":
            _export_html(self, path)
        else:
            raise ValueError(f"unknown export format {fmt!r}; expected json, csv, or html")
        return path


# ---------------------------------------------------------------------------
# Metric helpers
# ---------------------------------------------------------------------------


def _first_trend_time(result: ReplayResult):
    for s in result.timeline.snapshots:
        if s.market_regime in _TREND_REGIMES:
            return s.timestamp
    return None


def _strategy_shares(result: ReplayResult) -> dict[str, float]:
    snapshots = result.timeline.snapshots
    total = len(snapshots)
    if total == 0:
        return {}
    counts: Counter[str] = Counter()
    for s in snapshots:
        if s.recommended_strategies:
            counts[s.recommended_strategies[0].strategy] += 1
    return {name: count / total for name, count in counts.items()}


def _transition_rate(result: ReplayResult) -> float:
    total = result.summary.total_candles
    if total == 0:
        return 0.0
    return result.summary.transitions_detected / total


def _severity(diff: SnapshotDiff, config: CompareConfig) -> float:
    """Weighted sum documented in ``CompareConfig`` — see that class."""
    changed = {c.field: c for c in diff.snapshot_changes}
    score = 0.0
    if "market_regime" in changed:
        score += config.regime_change_weight
    if "market_bias" in changed:
        score += config.bias_change_weight
    if "market_structure" in changed:
        score += config.structure_change_weight
    if "trend_strength" in changed:
        score += config.trend_strength_change_weight
    if "regime_transition" in changed:
        score += config.transition_change_weight
    if "trade_allowed" in changed:
        score += config.trade_allowed_change_weight
    if "confidence" in changed:
        change = changed["confidence"]
        score += config.confidence_delta_weight * abs(change.after - change.before)
    if "market_quality" in changed:
        change = changed["market_quality"]
        score += config.quality_delta_weight * abs(change.after - change.before)
    score += config.feature_change_weight * len(diff.feature_changes)
    score += config.reason_or_warning_change_weight * (
        len(diff.reasons_added)
        + len(diff.reasons_removed)
        + len(diff.warnings_added)
        + len(diff.warnings_removed)
    )
    return score


# ---------------------------------------------------------------------------
# Export helpers
# ---------------------------------------------------------------------------


def _export_json(cmp: ReplayComparison, path: Path) -> None:
    payload = {
        "summary": json.loads(cmp.summary().model_dump_json()),
        "divergence_points": [json.loads(d.model_dump_json()) for d in cmp.divergence_points()],
    }
    path.write_text(json.dumps(payload, indent=2, sort_keys=True))


def _export_csv(cmp: ReplayComparison, path: Path) -> None:
    fieldnames = ("a_timestamp", "b_timestamp", "severity", "diff_json")
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for d in cmp.divergence_points():
            writer.writerow(
                {
                    "a_timestamp": d.a_timestamp.isoformat(),
                    "b_timestamp": d.b_timestamp.isoformat(),
                    "severity": _severity(d, cmp._config),
                    "diff_json": d.model_dump_json(),
                }
            )


def _export_html(cmp: ReplayComparison, path: Path) -> None:
    summary = cmp.summary()
    points = cmp.divergence_points()
    rows = "\n".join(
        "<tr>"
        f"<td>{html_lib.escape(d.a_timestamp.isoformat())}</td>"
        f"<td>{html_lib.escape(d.b_timestamp.isoformat())}</td>"
        f"<td>{_severity(d, cmp._config):.1f}</td>"
        f"<td>{html_lib.escape(', '.join(c.field for c in d.snapshot_changes))}</td>"
        "</tr>"
        for d in points
    )
    doc = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Replay comparison</title>
<style>
body {{ font-family: sans-serif; margin: 2rem; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border: 1px solid #ccc; padding: 6px 10px; text-align: left; }}
th {{ background: #f0f0f0; }}
</style></head>
<body>
<h1>Replay comparison: {html_lib.escape(summary.replay_id_a)} vs \
{html_lib.escape(summary.replay_id_b)}</h1>
<p>Alignment: {html_lib.escape(summary.alignment)}</p>
<ul>
<li>Trend detection delay (s): {summary.trend_detection_delay_seconds}</li>
<li>Regime stability delta: {summary.regime_stability_delta}</li>
<li>Confidence stats delta: {html_lib.escape(json.dumps(summary.confidence_stats_delta))}</li>
<li>Quality stats delta: {html_lib.escape(json.dumps(summary.quality_stats_delta))}</li>
<li>Strategy ranking delta: {html_lib.escape(json.dumps(summary.strategy_ranking_delta))}</li>
<li>Transition rate delta: {summary.transition_rate_delta}</li>
<li>Divergence points: {summary.divergence_point_count} / {summary.total_candles_compared}</li>
</ul>
<h2>Divergence points</h2>
<table>
<tr><th>A timestamp</th><th>B timestamp</th><th>Severity</th><th>Changed fields</th></tr>
{rows}
</table>
</body></html>
"""
    path.write_text(doc)


__all__ = ["ReplayComparison"]
