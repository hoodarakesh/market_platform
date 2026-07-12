"""M1 trace models — canonical source for MRE's ``DecisionTrace`` payload.

Historically the shape lived in ``mre.contracts`` while this milestone was
in-flight; going forward downstream code imports these from ``mie.trace``.
"""

from .models import EvaluationTrace, LayerTrace

__all__ = ["EvaluationTrace", "LayerTrace"]
