"""``SnapshotDiff`` computation (§14).

Two sources feed a diff:

- The two ``MarketSnapshot`` objects — their scalar fields (regime, bias,
  confidence, ...) diff directly; ``reasons``/``warnings`` diff as sets.
- Each candle's ``DecisionTrace`` (if traces were enabled) — every layer's
  ``contributions`` dict is a source of named numeric "features." Diffing
  these is what lets you answer "why did confidence drop" by walking
  contribution deltas back through the ``FeatureDependencyGraph``.

"Material change" filtering (relative % or absolute delta, whichever fires
first) keeps float-wiggle noise out of ``feature_changes`` — not every
0.0001 shift in an EMA is interesting.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..contracts import (
    DecisionTrace,
    FeatureChange,
    FieldChange,
    LayerContributionChange,
    SnapshotDiff,
)

if TYPE_CHECKING:
    from mie.contracts import MarketSnapshot

_SNAPSHOT_FIELDS = (
    "market_bias",
    "session_phase",
    "market_regime",
    "previous_regime",
    "regime_transition",
    "trend_strength",
    "volatility",
    "market_structure",
    "confidence",
    "market_quality",
    "trade_allowed",
    "recommended_direction",
)


def diff_snapshots(
    a: MarketSnapshot,
    b: MarketSnapshot,
    trace_a: DecisionTrace | None = None,
    trace_b: DecisionTrace | None = None,
    *,
    material_change_relative_pct: float = 1.0,
    material_change_absolute: float = 0.5,
) -> SnapshotDiff:
    """Diff two snapshots (+ optional traces) into a ``SnapshotDiff``."""
    snapshot_changes = _diff_scalar_fields(a, b)
    reasons_added, reasons_removed = _diff_lists(a.reasons, b.reasons)
    warnings_added, warnings_removed = _diff_lists(a.warnings, b.warnings)

    contribution_changes: list[LayerContributionChange] = []
    feature_changes: list[FeatureChange] = []
    if trace_a is not None and trace_b is not None:
        contribution_changes, feature_changes = _diff_traces(
            trace_a,
            trace_b,
            material_change_relative_pct=material_change_relative_pct,
            material_change_absolute=material_change_absolute,
        )

    return SnapshotDiff(
        a_timestamp=a.timestamp,
        b_timestamp=b.timestamp,
        snapshot_changes=snapshot_changes,
        feature_changes=feature_changes,
        contribution_changes=contribution_changes,
        reasons_added=reasons_added,
        reasons_removed=reasons_removed,
        warnings_added=warnings_added,
        warnings_removed=warnings_removed,
    )


def _diff_scalar_fields(a: MarketSnapshot, b: MarketSnapshot) -> list[FieldChange]:
    changes = []
    for field_name in _SNAPSHOT_FIELDS:
        before = getattr(a, field_name)
        after = getattr(b, field_name)
        if before != after:
            changes.append(
                FieldChange(
                    field=field_name,
                    before=_serialize(before),
                    after=_serialize(after),
                )
            )
    return changes


def _serialize(value):
    return value.value if hasattr(value, "value") else value


def _diff_lists(before: list[str], after: list[str]) -> tuple[list[str], list[str]]:
    added = [x for x in after if x not in before]
    removed = [x for x in before if x not in after]
    return added, removed


def _diff_traces(
    trace_a: DecisionTrace,
    trace_b: DecisionTrace,
    *,
    material_change_relative_pct: float,
    material_change_absolute: float,
) -> tuple[list[LayerContributionChange], list[FeatureChange]]:
    layers_a = {lt.layer: lt for lt in trace_a.evaluation.layers}
    layers_b = {lt.layer: lt for lt in trace_b.evaluation.layers}

    contribution_changes: list[LayerContributionChange] = []
    feature_changes: list[FeatureChange] = []

    for layer_name in sorted(set(layers_a) | set(layers_b)):
        before_contribs = layers_a[layer_name].contributions if layer_name in layers_a else {}
        after_contribs = layers_b[layer_name].contributions if layer_name in layers_b else {}
        if before_contribs != after_contribs:
            contribution_changes.append(
                LayerContributionChange(
                    layer=layer_name,
                    contributions_before=before_contribs,
                    contributions_after=after_contribs,
                )
            )
        for key in sorted(set(before_contribs) | set(after_contribs)):
            before_val = before_contribs.get(key)
            after_val = after_contribs.get(key)
            if before_val == after_val:
                continue
            if not _is_material_change(
                before_val, after_val, material_change_relative_pct, material_change_absolute
            ):
                continue
            delta = (
                after_val - before_val
                if before_val is not None and after_val is not None
                else None
            )
            feature_changes.append(
                FeatureChange(
                    key=f"{layer_name}.{key}",
                    before=before_val,
                    after=after_val,
                    delta=delta,
                )
            )

    return contribution_changes, feature_changes


def _is_material_change(
    before: float | None,
    after: float | None,
    relative_pct: float,
    absolute: float,
) -> bool:
    """A value appearing/disappearing is always material; otherwise fires on
    whichever threshold (relative % or absolute delta) trips first."""
    if before is None or after is None:
        return True
    delta = abs(after - before)
    if delta >= absolute:
        return True
    return before != 0 and (delta / abs(before) * 100.0) >= relative_pct


__all__ = ["diff_snapshots"]
