"""Reports — summary (§13.1), health (§13.2), knowledge (§16). Benchmarks
live on ``ReplayContext``."""

from .health import build_health_report
from .knowledge import build_knowledge
from .summary import build_summary

__all__ = ["build_summary", "build_health_report", "build_knowledge"]
