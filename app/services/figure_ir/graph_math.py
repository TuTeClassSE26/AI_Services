"""Safe reading of a function written the way a question writes it (x^3 - 3x + 1, 2sin(x), e^x)."""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Callable
from functools import lru_cache
from tokenize import TokenError

import sympy as sp
from sympy.core.sympify import SympifyError
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

logger = logging.getLogger(__name__)

_PARSE_ERRORS = (
    SympifyError,
    SyntaxError,
    TokenError,
    TypeError,
    ValueError,
    AttributeError,
    NameError,
    ArithmeticError,
    RecursionError,
)

_X = sp.Symbol("x", real=True)
_ALLOWED = re.compile(r"^[0-9x+\-*/^()., |a-z]+$")
_FUNCTIONS = {
    "sin": sp.sin,
    "cos": sp.cos,
    "tan": sp.tan,
    "cot": sp.cot,
    "sqrt": sp.sqrt,
    "ln": sp.log,
    # "log x" is the common (base 10) logarithm in Vietnamese textbooks; "ln" is natural.
    "log": lambda value: sp.log(value) / sp.log(10),
    "exp": sp.exp,
    "abs": sp.Abs,
    "pi": sp.pi,
    "e": sp.E,
    "x": _X,
}
_TRANSFORMS = (
    *standard_transformations,
    implicit_multiplication_application,
    convert_xor,
)


def _normalize(raw: str) -> str | None:
    text = raw.strip().lower().replace("²", "^2").replace("³", "^3").replace("π", "pi")
    text = text.replace("\\", "").replace("{", "(").replace("}", ")").replace("−", "-")
    text = re.sub(r"\|([^|]{1,40})\|", r"abs(\1)", text)
    text = re.sub(
        r"log_?\(?(\d+(?:\.\d+)?)\)?\s*\(([^()]+)\)", r"(ln(\2)/ln(\1))", text
    )
    text = text.replace(",", ".")
    if not text or not _ALLOWED.fullmatch(text) or len(text) > 80:
        return None
    words = set(re.findall(r"[a-z]+", text))
    if not words <= set(_FUNCTIONS):
        return None
    return text


@lru_cache(maxsize=256)
def compile_expression(raw: str) -> Callable[[float], float | None] | None:
    """A function y(x), or None when the text is not a plain function of x."""
    text = _normalize(raw)
    if text is None:
        return None
    try:
        expression = parse_expr(
            text, local_dict=dict(_FUNCTIONS), transformations=_TRANSFORMS
        )
    except _PARSE_ERRORS:
        logger.debug("graph expression not readable chars=%s", len(text), exc_info=True)
        return None
    if not isinstance(expression, sp.Expr) or expression.free_symbols - {_X}:
        return None
    try:
        numeric = sp.lambdify(_X, expression, modules="math")
    except _PARSE_ERRORS:
        logger.debug(
            "graph expression not evaluable chars=%s", len(text), exc_info=True
        )
        return None

    def evaluate(x: float) -> float | None:
        try:
            value = numeric(x)
        except (ArithmeticError, ValueError, TypeError, OverflowError):
            return None
        if isinstance(value, complex) or not isinstance(value, (int, float)):
            return None
        value = float(value)
        return value if math.isfinite(value) and abs(value) < 1e6 else None

    return evaluate
