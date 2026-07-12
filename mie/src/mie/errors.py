"""Exception types raised by MIE.

Degradation paths (short series, missing keys, NaN last-value) do NOT raise —
they produce a degraded MarketSnapshot. Exceptions are reserved for programmer
error and hard contract violations.
"""


class MIEError(Exception):
    """Base class for all MIE exceptions."""


class MIEConfigError(MIEError):
    """Raised at config load time when YAML fails schema/semantic validation."""


class MIEInputError(MIEError):
    """Raised when MarketInputs / store fail preconditions that cannot be degraded.

    Example: raw namespace is not frozen when passed into evaluate().
    """


class NamespaceFrozenError(MIEError):
    """Raised by MarketFeatureStore.set() when writing to a frozen namespace."""


class NamespaceOwnershipError(MIEError):
    """Raised by MarketFeatureStore.set() when writing to a namespace not owned by the caller."""


class UnknownNamespaceError(MIEError):
    """Raised when a namespace prefix does not appear in the registered ownership table."""


class UnsafeExpressionError(MIEError):
    """Raised when a strategy rule expression contains a disallowed AST node.

    The safe evaluator (``mie.recommend.expr``) accepts only comparisons,
    boolean logic, basic arithmetic, literals, and dotted-key lookups against
    the store. Anything else — function calls, imports, subscripts, lambdas,
    walrus, comprehensions — trips this error at config load time.
    """
