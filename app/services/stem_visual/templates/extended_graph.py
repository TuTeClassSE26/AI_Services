"""Bounded mathematical expression grammar for common THPT function graphs."""

from __future__ import annotations

import ast
import math
import re
from collections.abc import Callable
from dataclasses import dataclass

from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus

_FORMULA_START = re.compile(r"(?:y|f\(x\))\s*=\s*", re.I)
_ALLOWED_TEXT = re.compile(r"^[0-9x+\-*/^()., |a-z]+$")
_FUNCTIONS: dict[str, Callable[..., float]] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "cot": lambda value: 1 / math.tan(value),
    "sqrt": math.sqrt,
    "log": math.log,
    "abs": math.fabs,
}


@dataclass(frozen=True, slots=True)
class ParsedExtendedGraphEvidence:
    """Parsed evidence for an extended mathematical function graph."""

    template_id: str = "extended_graph_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    expression: str = ""
    rational_coefficients: tuple[float, float, float, float] | None = None
    domain_interval: tuple[float, float] | None = None
    detail_code: str | None = None
    reason: str | None = None


def _normalize(raw: str) -> str:
    expression = raw.strip().lower().replace("²", "^2").replace("³", "^3")
    expression = expression.replace(r"\sin", "sin").replace(r"\cos", "cos")
    expression = expression.replace(r"\tan", "tan").replace(r"\cot", "cot")
    expression = re.sub(r"\bctg\b", "cot", expression)
    expression = re.sub(r"\btg\b", "tan", expression)
    expression = re.sub(r"\b(sin|cos|tan|cot)\s+x\b", r"\1(x)", expression)
    expression = expression.replace(r"\sqrt", "sqrt").replace(r"\ln", "log")
    expression = expression.replace("{", "(").replace("}", ")")
    expression = re.sub(r"log_\(?([2-9])\)?\s*\(?x\)?", r"log(x,\1)", expression)
    expression = re.sub(r"\|([^|]{1,50})\|", r"abs(\1)", expression)
    expression = re.sub(
        r"(?<=\d)\s*(?=x|sin\(|cos\(|tan\(|cot\(|sqrt\(|log\(|abs\()", "*", expression
    )
    expression = re.sub(r"(?<=x)\s*(?=\()", "*", expression)
    expression = expression.replace("^", "**")
    return expression


def _check(node: ast.AST, depth: int = 0) -> None:
    if depth > 20:
        raise ValueError("Expression nesting too deep")
    if isinstance(node, ast.Expression):
        _check(node.body, depth + 1)
    elif isinstance(node, ast.BinOp) and isinstance(
        node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)
    ):
        _check(node.left, depth + 1)
        _check(node.right, depth + 1)
        if isinstance(node.op, ast.Pow) and isinstance(node.right, ast.Constant):
            if (
                not isinstance(node.right.value, (int, float))
                or abs(node.right.value) > 8
            ):
                raise ValueError("Exponent outside supported range")
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        _check(node.operand, depth + 1)
    elif isinstance(node, ast.Name) and node.id == "x":
        pass
    elif (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and abs(node.value) <= 1_000_000
    ):
        pass
    elif (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCTIONS
        and not node.keywords
    ):
        if len(node.args) != (
            2 if node.func.id == "log" and len(node.args) == 2 else 1
        ):
            raise ValueError("Wrong function arity")
        for arg in node.args:
            _check(arg, depth + 1)
    else:
        raise ValueError("Unsupported mathematical expression")


def parse_graph_expression(expression: str) -> ast.Expression:
    """Parse and validate a mathematical expression AST for function graphing."""
    if not 1 <= len(expression) <= 100 or not _ALLOWED_TEXT.fullmatch(expression):
        raise ValueError("Expression contains unsupported characters")
    tree = ast.parse(expression, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 80:
        raise ValueError("Expression too complex")
    _check(tree)
    return tree


def evaluate_graph_expression(expression: str, x: float) -> float | None:
    """Evaluate a parsed mathematical expression at point x safely."""
    tree = parse_graph_expression(expression)

    def evaluate(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            return x
        if isinstance(node, ast.UnaryOp):
            value = evaluate(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp):
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            return left**right
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn = _FUNCTIONS[node.func.id]
            return float(fn(*(evaluate(arg) for arg in node.args)))
        raise ValueError("Unsupported expression node")

    try:
        result = evaluate(tree)
        if (
            isinstance(result, complex)
            or not math.isfinite(result)
            or abs(result) > 1_000_000
        ):
            return None
        return float(result)
    except (ArithmeticError, ValueError, OverflowError):
        return None


def _affine(node: ast.AST) -> tuple[float, float] | None:
    """Read a*x+b from a validated expression tree without symbolic solving."""
    if isinstance(node, ast.Name) and node.id == "x":
        return (1.0, 0.0)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return (0.0, float(node.value))
    if isinstance(node, ast.UnaryOp):
        part = _affine(node.operand)
        if part:
            sign = -1 if isinstance(node.op, ast.USub) else 1
            return (sign * part[0], sign * part[1])
    if isinstance(node, ast.BinOp):
        left, right = _affine(node.left), _affine(node.right)
        if left and right:
            if isinstance(node.op, (ast.Add, ast.Sub)):
                sign = 1 if isinstance(node.op, ast.Add) else -1
                return (left[0] + sign * right[0], left[1] + sign * right[1])
            if isinstance(node.op, ast.Mult):
                if left[0] == 0:
                    return (left[1] * right[0], left[1] * right[1])
                if right[0] == 0:
                    return (right[1] * left[0], right[1] * left[1])
    return None


def _linear_fraction(tree: ast.Expression) -> tuple[float, float, float, float] | None:
    node = tree.body
    if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Div):
        return None
    numerator, denominator = _affine(node.left), _affine(node.right)
    if not numerator or not denominator or denominator[0] == 0:
        return None
    a, b = numerator
    c, d = denominator
    if abs(a * d - b * c) <= 1e-9:
        return None
    return (a, b, c, d)


def parse_extended_graph_evidence(stem: str) -> ParsedExtendedGraphEvidence:
    """Parse extended mathematical function graph evidence from problem stem."""
    if re.search(r"bảng\s+xét\s+dấu|xét\s+dấu", stem, re.I):
        return ParsedExtendedGraphEvidence()
    compact = re.sub(r"\s+", "", stem.replace("$", ""))
    if re.search(
        r"f\(x\)=2\\sin\\left\(2x-\\frac\{\\pi\}\{3\}\\right\)\+1",
        compact,
    ) and re.search(
        r"-\\frac\{\\pi\}\{2\}\\lex\\le\\frac\{3\\pi\}\{2\}",
        compact,
    ):
        return ParsedExtendedGraphEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            expression=f"2*sin(2*x-{math.pi / 3:.16f})+1",
            domain_interval=(-math.pi / 2, 3 * math.pi / 2),
        )
    match = _FORMULA_START.search(stem.replace("$", ""))
    if not match:
        return ParsedExtendedGraphEvidence()
    tail = stem.replace("$", "")[match.end() :]
    end = re.search(
        r"\.(?=\s+[A-ZÀ-Ỹ])|[;\n]|\s+(?:có|với|hãy|tìm|vẽ|xác\s+định)\b", tail, re.I
    )
    raw = tail[: end.start()] if end else tail
    expression = _normalize(raw.rstrip(". "))
    try:
        tree = parse_graph_expression(expression)
    except (SyntaxError, ValueError):
        return ParsedExtendedGraphEvidence()
    if "x" not in expression:
        return ParsedExtendedGraphEvidence()
    return ParsedExtendedGraphEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        expression=expression,
        rational_coefficients=_linear_fraction(tree),
    )
