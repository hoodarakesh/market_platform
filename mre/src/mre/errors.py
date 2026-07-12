"""MRE exception types.

Point-in-time and namespace violations raise loudly at the boundary they're
detected on so a replay that would otherwise silently produce wrong results
fails fast instead.
"""


class MREError(Exception):
    """Base class for all MRE exceptions."""


class MREConfigError(MREError):
    """Raised at config load time when YAML fails schema/semantic validation."""


class PointInTimeViolationError(MREError):
    """Data with timestamp > as_of tried to enter the store.

    This is a correctness bug in the FeatureBuilder or the repository query,
    not a data issue. Callers should not attempt to catch and continue.
    """


class FrozenNamespaceViolationError(MREError):
    """A component tried to write to a namespace that was already frozen."""


class FutureLeakageError(MREError):
    """An indicator's output depends on a value with timestamp > as_of."""


class BookmarkError(MREError):
    """Bookmark label collision, unknown label, or persistence failure."""


class ReplayStateError(MREError):
    """seek()/pause()/resume()/stop() called from an incompatible state."""
