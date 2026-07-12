"""``benchmark_lab`` exception types."""


class BenchmarkLabError(Exception):
    """Base class for all benchmark_lab exceptions."""


class BenchmarkLabConfigError(BenchmarkLabError):
    """Raised at config load time when YAML fails schema/semantic validation."""


class SessionNotFoundError(BenchmarkLabError):
    """Raised when a session_id doesn't exist in the dataset."""


class SessionExistsError(BenchmarkLabError):
    """Raised when ``add`` targets a session_id that already exists."""


class InvalidTransitionError(BenchmarkLabError):
    """Raised when a benchmark-status transition isn't allowed from the
    session's current status."""


class SessionLockedError(BenchmarkLabError):
    """Raised when a LOCKED session is modified or removed without
    unlocking first."""


class ValidationFailedError(BenchmarkLabError):
    """Raised by ``benchmark validate`` when one or more sessions fail
    schema or consistency checks."""
