"""Safe expression evaluator for strategy ``require:`` clauses.

Design goals:

- Grammar is a strict subset of Python: comparisons, boolean logic (``and`` /
  ``or`` / ``not``), unary +/-, arithmetic (``+ - * /``), literals, and
  dotted-name lookups (``hourly.ema9``, ``external.vix``).
- No function calls, no imports, no subscripts, no lambdas, no attribute
  access whose base is anything other than a bare ``Name``. Any of those
  raises ``UnsafeExpressionError`` at parse time.
- Missing store keys evaluate to ``None``; any comparison involving ``None``
  is ``False``. This makes "rule failed because required data absent"
  behave like "rule failed" — which is what strategy authors expect.
- Expressions are parsed once at config load and reused for every ``evaluate()``.

The public surface is just two functions:

- ``parse_expression(source)`` → ``ast.Expression`` (validated once).
- ``evaluate_expression(tree, store)`` → ``bool``.
"""

from __future__ import annotations

import ast
import operator
from typing import TYPE_CHECKING, Any

from ..errors import UnsafeExpressionError

if TYPE_CHECKING:
    from ..feature_store.protocol import MarketFeatureStore


# ---------------------------------------------------------------------------
# Whitelists
# ---------------------------------------------------------------------------


_COMPARE_OPS: dict[type, Any] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}

_BINARY_OPS: dict[type, Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


# Nodes we structurally accept. Whitelisting > blacklisting: any node type not
# in this set — Call, Import, Lambda, Subscript, ListComp, IfExp, GeneratorExp,
# NamedExpr, Starred, JoinedStr, FormattedValue, Attribute-on-non-Name, etc. —
# raises ``UnsafeExpressionError`` during ``parse_expression``.
_ALLOWED_NODES: frozenset[type] = frozenset(
    {
        ast.Expression,
        ast.Compare,
        ast.BoolOp,
        ast.And,
        ast.Or,
        ast.UnaryOp,
        ast.Not,
        ast.USub,
        ast.UAdd,
        ast.BinOp,
        ast.Constant,
        ast.Name,
        ast.Attribute,
        # Comparison operators
        ast.Eq,
        ast.NotEq,
        ast.Lt,
        ast.LtE,
        ast.Gt,
        ast.GtE,
        # Arithmetic operators
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.Div,
        # ast.Load is the context that appears on Name/Attribute during read
        ast.Load,
    }
)


# ---------------------------------------------------------------------------
# Parsing (called once at load time)
# ---------------------------------------------------------------------------


def parse_expression(source: str) -> ast.Expression:
    """Parse ``source`` into an AST and reject any disallowed node.

    Raises ``UnsafeExpressionError`` with a message pinpointing the offending
    construct. The returned AST is safe to pass repeatedly to
    ``evaluate_expression``.
    """
    if not isinstance(source, str):
        raise UnsafeExpressionError(f"expression must be a string, got {type(source).__name__}")
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError as e:
        raise UnsafeExpressionError(f"syntax error in {source!r}: {e}") from e

    for node in ast.walk(tree):
        node_type = type(node)
        if node_type not in _ALLOWED_NODES:
            raise UnsafeExpressionError(
                f"disallowed node {node_type.__name__!r} in expression {source!r}"
            )
        # Attribute chains must terminate on a bare ``Name`` (i.e. resolve to a
        # dotted key like ``hourly.ema9``). Reject things like
        # ``foo().bar`` or ``(1+2).bar`` even if their inner nodes look OK.
        if isinstance(node, ast.Attribute):
            base = node.value
            while isinstance(base, ast.Attribute):
                base = base.value
            if not isinstance(base, ast.Name):
                raise UnsafeExpressionError(
                    f"attribute base must be a name in {source!r}"
                )
        # Names are only used to introduce a dotted key. A bare ``Name`` on
        # its own (e.g. ``vix`` with no dots) is still allowed — the store
        # lookup will return ``None`` unless that literal key exists.
    return tree


def extract_store_keys(tree: ast.Expression) -> list[str]:
    """Return every dotted / bare store key referenced in ``tree`` (sorted, deduped).

    Used at strategy load time to precompute each rule's ``features_read``
    contribution, so the M1 trace tooling can report which store keys a
    strategy actually consulted without instrumenting the evaluator.
    """
    keys: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            keys.add(_flatten_attribute(node))
        elif isinstance(node, ast.Name):
            # Only bare names that aren't part of a larger attribute chain
            # count here. Since ``_flatten_attribute`` already reads the
            # base ``Name`` of an ``Attribute`` chain, we would double-count
            # it — but ``ast.walk`` yields both, and we're OK with a bare
            # ``vix`` entry appearing alongside ``hourly.adx`` because both
            # are distinct store lookups.
            keys.add(node.id)
    # Prune any bare-Name entries that are just the base of a dotted key.
    return sorted(k for k in keys if k not in {kk.split(".", 1)[0] for kk in keys if "." in kk} or "." in k)


# ---------------------------------------------------------------------------
# Evaluation (called during recommend())
# ---------------------------------------------------------------------------


def evaluate_expression(tree: ast.Expression, store: MarketFeatureStore) -> bool:
    """Evaluate a pre-parsed expression against ``store``. Missing key → False."""
    result = _eval(tree.body, store)
    return bool(result)


def _eval(node: ast.AST, store: MarketFeatureStore) -> Any:
    if isinstance(node, ast.Constant):
        return node.value

    if isinstance(node, ast.Name):
        # Bare name — used as a top-level store key.
        return store.get(node.id) if store.exists(node.id) else None

    if isinstance(node, ast.Attribute):
        key = _flatten_attribute(node)
        return store.get(key) if store.exists(key) else None

    if isinstance(node, ast.UnaryOp):
        val = _eval(node.operand, store)
        if isinstance(node.op, ast.Not):
            return not bool(val)
        if val is None:
            return None
        if isinstance(node.op, ast.USub):
            return -val
        if isinstance(node.op, ast.UAdd):
            return +val

    if isinstance(node, ast.BinOp):
        left = _eval(node.left, store)
        right = _eval(node.right, store)
        if left is None or right is None:
            return None
        op = _BINARY_OPS.get(type(node.op))
        if op is None:
            raise UnsafeExpressionError(f"unhandled binary op {type(node.op).__name__}")
        try:
            return op(left, right)
        except ZeroDivisionError:
            return None

    if isinstance(node, ast.BoolOp):
        # Missing values behave like False, matching "rule failed because data
        # absent" semantics. all()/any() short-circuit on the first decisive value.
        if isinstance(node.op, ast.And):
            return all(_eval(v, store) for v in node.values)
        if isinstance(node.op, ast.Or):
            return any(_eval(v, store) for v in node.values)

    if isinstance(node, ast.Compare):
        left = _eval(node.left, store)
        for op_node, comparator in zip(node.ops, node.comparators, strict=True):
            right = _eval(comparator, store)
            if left is None or right is None:
                return False
            op = _COMPARE_OPS.get(type(op_node))
            if op is None:
                raise UnsafeExpressionError(f"unhandled compare op {type(op_node).__name__}")
            if not op(left, right):
                return False
            left = right
        return True

    # Anything else was already rejected at parse time; hitting this line means
    # someone constructed a tree without going through parse_expression.
    raise UnsafeExpressionError(f"unhandled node {type(node).__name__}")


def _flatten_attribute(node: ast.Attribute) -> str:
    parts: list[str] = []
    cur: ast.AST = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    # parse_expression already asserted the base is a Name.
    assert isinstance(cur, ast.Name)
    parts.append(cur.id)
    return ".".join(reversed(parts))


__all__ = ["parse_expression", "evaluate_expression", "extract_store_keys"]
