"""``LayerTrace`` + ``EvaluationTrace`` (spec §12.2).

Both models are ``frozen``. Determinism contract: given identical inputs,
``EvaluationTrace`` fields are byte-identical across runs *except* for the
``elapsed_us`` / ``total_elapsed_us`` timers. Downstream comparisons that
care about content but not perf use ``equals_ignoring_timing`` below.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LayerTrace(BaseModel):
    """One layer's contribution to an ``EvaluationTrace``."""

    model_config = ConfigDict(frozen=True)

    layer: str = Field(min_length=1)
    output: dict[str, Any] = Field(default_factory=dict)
    features_read: list[str] = Field(default_factory=list)
    contributions: dict[str, float] = Field(default_factory=dict)
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    elapsed_us: int = Field(default=0, ge=0)


class EvaluationTrace(BaseModel):
    """All layer traces for one ``evaluate_traced()`` call."""

    model_config = ConfigDict(frozen=True)

    schema_version: str = "1.0"
    layers: list[LayerTrace] = Field(default_factory=list)
    total_elapsed_us: int = Field(default=0, ge=0)

    def equals_ignoring_timing(self, other: EvaluationTrace) -> bool:
        """Content-equality that skips ``elapsed_us`` / ``total_elapsed_us``.

        Two traces from identical inputs must satisfy this — the timing
        fields legitimately vary run-to-run and shouldn't fail determinism
        checks.
        """
        if not isinstance(other, EvaluationTrace):
            return False
        if self.schema_version != other.schema_version:
            return False
        if len(self.layers) != len(other.layers):
            return False
        for a, b in zip(self.layers, other.layers, strict=True):
            if (
                a.layer != b.layer
                or a.output != b.output
                or a.features_read != b.features_read
                or a.contributions != b.contributions
                or a.reasons != b.reasons
                or a.warnings != b.warnings
            ):
                return False
        return True


__all__ = ["LayerTrace", "EvaluationTrace"]
