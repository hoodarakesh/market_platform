"""Dataset layer — paths, index, and the session manager (§Dataset Manager)."""

from .index import read_index, rebuild_index, write_index
from .manager import BenchmarkManager
from .paths import BenchmarkPaths, parse_session_id, session_id_for

__all__ = [
    "BenchmarkPaths",
    "session_id_for",
    "parse_session_id",
    "read_index",
    "write_index",
    "rebuild_index",
    "BenchmarkManager",
]
