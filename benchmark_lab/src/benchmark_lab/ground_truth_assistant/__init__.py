"""The Ground Truth Assistant — a rule-based heuristic that drafts
``ground_truth.yaml`` from OHLC data alone.

**Never imports or executes MIE code, in this module or anything under
it** (CI grep guard). Ground truth that MIE helped produce cannot be used
to validate MIE. The Assistant reads the MRE ``HistoricalDataRepository``
Protocol and MRE's own indicator library — never ``mre.compare``,
``mre.engine`` (which drives an actual MIE evaluation), or anything from
``mie`` itself.

The Assistant is starting-point tooling, not a source of truth. Every
field it produces carries a ``_reasoning`` entry; a human reviewer reads
it, agrees or overrides, then marks the session ``reviewed``.
"""

from .assistant import generate_draft

__all__ = ["generate_draft"]
