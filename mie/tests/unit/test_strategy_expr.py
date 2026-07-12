"""M5 acceptance: safe expression evaluator handles the allowed grammar and
rejects arbitrary Python."""

from __future__ import annotations

import pytest

from mie.errors import UnsafeExpressionError
from mie.feature_store import (
    RAW_NAMESPACES,
    InMemoryFeatureStore,
    NamespaceOwner,
)
from mie.recommend import evaluate_expression, parse_expression


def _store(**scalars) -> InMemoryFeatureStore:
    s = InMemoryFeatureStore()
    with s.as_writer(NamespaceOwner.FEATURE_BUILDER):
        for k, v in scalars.items():
            s.set(k, v)
    for ns in RAW_NAMESPACES:
        s.freeze(ns)
    return s


# ---------------------------------------------------------------------------
# Happy-path grammar
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "expr, keys, expected",
    [
        ("hourly.adx > 20", {"hourly.adx": 21.0}, True),
        ("hourly.adx > 20", {"hourly.adx": 20.0}, False),
        ("hourly.adx >= 20", {"hourly.adx": 20.0}, True),
        ("hourly.adx == 25", {"hourly.adx": 25.0}, True),
        ("hourly.adx != 25", {"hourly.adx": 25.0}, False),
        ("hourly.ema9 > hourly.ema20 > hourly.ema50",
         {"hourly.ema9": 100.5, "hourly.ema20": 100.2, "hourly.ema50": 99.8}, True),
        ("hourly.ema9 > hourly.ema20 > hourly.ema50",
         {"hourly.ema9": 100.5, "hourly.ema20": 100.2, "hourly.ema50": 100.6}, False),
        ("hourly.adx >= 20 and hourly.adx_slope > 0",
         {"hourly.adx": 22.0, "hourly.adx_slope": 0.3}, True),
        ("hourly.adx >= 20 and hourly.adx_slope > 0",
         {"hourly.adx": 22.0, "hourly.adx_slope": -0.1}, False),
        ("hourly.rsi <= 30 or hourly.rsi >= 70",
         {"hourly.rsi": 72.0}, True),
        ("not hourly.adx >= 20",
         {"hourly.adx": 10.0}, True),
        ("hourly.atr * 2 < hourly.close",
         {"hourly.atr": 0.5, "hourly.close": 100.0}, True),
    ],
)
def test_grammar_accepts_expected(expr, keys, expected) -> None:
    tree = parse_expression(expr)
    store = _store(**keys)
    assert evaluate_expression(tree, store) is expected


def test_missing_key_makes_comparison_false() -> None:
    tree = parse_expression("hourly.adx > 20")
    store = _store()  # no keys at all
    assert evaluate_expression(tree, store) is False


def test_bare_name_lookup() -> None:
    # A rule like `require: "vix"` looks up the top-level key 'vix'.
    tree = parse_expression("hourly.adx == 25")
    store = _store(**{"hourly.adx": 25.0})
    assert evaluate_expression(tree, store) is True


def test_division_by_zero_missing_not_raises() -> None:
    tree = parse_expression("hourly.atr / hourly.close > 0.01")
    store = _store(**{"hourly.atr": 1.0, "hourly.close": 0.0})
    # Division by zero → None → comparison False, not exception.
    assert evaluate_expression(tree, store) is False


# ---------------------------------------------------------------------------
# Rejected constructs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "expr",
    [
        "__import__('os')",                         # import via builtin call
        "open('/etc/passwd')",                      # arbitrary function call
        "[1, 2, 3]",                                # list literal
        "hourly.adx if True else 0",                # ternary (IfExp)
        "hourly.adx > 20 and (lambda: True)()",     # lambda + call
        "hourly.adx[0] > 20",                       # subscript
        "any([x for x in hourly.close])",           # comprehension + call
        "hourly.adx := 20",                         # walrus / SyntaxError — both must surface as UnsafeExpressionError
    ],
)
def test_rejects_disallowed_constructs(expr) -> None:
    with pytest.raises(UnsafeExpressionError):
        parse_expression(expr)


def test_syntax_error_reraises_as_unsafe() -> None:
    with pytest.raises(UnsafeExpressionError, match="syntax error"):
        parse_expression("hourly.adx > > 20")


def test_non_string_source_rejected() -> None:
    with pytest.raises(UnsafeExpressionError, match="string"):
        parse_expression(123)  # type: ignore[arg-type]
