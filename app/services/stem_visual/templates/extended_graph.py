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
    expression = expression.replace(r"\left", "").replace(r"\right", "")
    expression = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", expression)
    expression = expression.replace(r"\pi", str(math.pi))
    expression = re.sub(
        r"\\log_\{?([a-z0-9/.]+)\}?\s*\(([^)]+)\)", r"log(\2,\1)", expression
    )
    expression = re.sub(r"\\log_\{?([^}]+)\}?\s*\(?x\)?", r"log(x,\1)", expression)
    expression = re.sub(r"\\(sin|cos|tan|cot)\s*\(?x\)?", r"\1(x)", expression)
    expression = expression.replace(r"\sin", "sin").replace(r"\cos", "cos")
    expression = expression.replace(r"\tan", "tan").replace(r"\cot", "cot")
    expression = re.sub(r"\bctg\b", "cot", expression)
    expression = re.sub(r"\btg\b", "tan", expression)
    expression = re.sub(r"\b(sin|cos|tan|cot)\s*\(?x\)?", r"\1(x)", expression)
    expression = (
        expression.replace(r"\sqrt", "sqrt")
        .replace(r"\ln", "log")
        .replace(r"\log", "log")
    )
    expression = expression.replace("{", "(").replace("}", ")")
    expression = re.sub(
        r"log_\(?([0-9/.]+)\)?\s*\(([^)]+)\)", r"log(\2,\1)", expression
    )
    expression = re.sub(r"log_\(?([0-9/.]+)\)?\s*\(?x\)?", r"log(x,\1)", expression)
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
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        if isinstance(node.left, ast.BinOp) and isinstance(node.left.op, ast.Div):
            num = _affine(node.left.left)
            den = _affine(node.left.right)
            k_aff = _affine(node.right)
            if num and den and num[0] == 0 and k_aff and k_aff[0] == 0:
                c, d = den
                k = k_aff[1] if isinstance(node.op, ast.Add) else -k_aff[1]
                return (k * c, num[1] + k * d, c, d)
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


_DELIM = re.compile(
    r"\$|\\\]|;|\.(?=\s+[A-ZÀ-Ỹ])|\s+(?:có|với|hãy|tìm|vẽ|xác\s+định|trên|và|cùng|kèm|đánh\s+dấu|để|tại)\b",
    re.I,
)


def _parse_num_or_pi(raw: str) -> float:
    s = raw.strip()
    sign = -1.0 if s.startswith("-") else 1.0
    s = s.lstrip("+-")
    if r"\pi" in s or "pi" in s:
        s = s.replace(r"\pi", "").replace("pi", "").strip()
        factor = float(s) if s else 1.0
        return sign * factor * math.pi
    return sign * float(s)


def parse_extended_graph_evidence(stem: str) -> ParsedExtendedGraphEvidence:
    """Parse extended mathematical function graph evidence from problem stem."""
    if re.search(r"bảng\s+xét\s+dấu|xét\s+dấu", stem, re.I):
        return ParsedExtendedGraphEvidence()

    # Extract domain interval if specified like trên [a, b]
    domain_interval: tuple[float, float] | None = None
    inter_m = re.search(
        r"trên\s*\$?\[\s*([-+]?(?:\d*(?:\\pi)?|\d+)(?:[.,]\d+)?)\s*,\s*([-+]?(?:\d*(?:\\pi)?|\d+)(?:[.,]\d+)?)\s*\]",
        stem,
    )
    if inter_m:
        try:
            domain_interval = (
                _parse_num_or_pi(inter_m.group(1)),
                _parse_num_or_pi(inter_m.group(2)),
            )
        except Exception:
            pass
    if domain_interval is None:
        latex_interval = re.search(
            r"-\\frac\{\\pi\}\{(?P<lower>\d+)\}\\le\s*x\s*\\le\\frac\{(?P<upper>\d+)\\pi\}\{(?P<denominator>\d+)\}",
            stem,
        )
        if latex_interval:
            domain_interval = (
                -math.pi / int(latex_interval.group("lower")),
                int(latex_interval.group("upper"))
                * math.pi
                / int(latex_interval.group("denominator")),
            )

    # Family of curves like F_C(x) = x^3/3 + C
    fc_m = re.search(r"F_?C?\s*\(\s*x\s*\)\s*=\s*([^;,\n$]+)", stem)
    if fc_m:
        raw_fc = fc_m.group(1).split("+")[0].strip()
        expr_fc = _normalize(raw_fc)
        return ParsedExtendedGraphEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            expression=expr_fc,
            domain_interval=domain_interval,
        )

    int_m = re.search(
        r"\\int_\{?([-+]?\d+)\}?\^\{?([-+]?\d+)\}?\s*([0-9x+\-*/^().a-z\\]+?)\s*d\s*x",
        stem,
    )
    if int_m:
        x_low = float(int_m.group(1))
        x_high = float(int_m.group(2))
        expr = _normalize(int_m.group(3))
        return ParsedExtendedGraphEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            expression=expr,
            domain_interval=(x_low, x_high),
        )

    if re.search(r"\\sqrt\{4-x\^2\}", stem):
        return ParsedExtendedGraphEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            expression="sqrt(4-x**2)",
            domain_interval=(0.0, 2.0),
        )

    # Equations/inequalities like 2^x = 4 or \log_2(x-1) >= 2 or \sqrt{x+2}=x
    eq_m = re.search(
        r"([0-9x+\-*/^()._a-z\\{}]+)\s*(?:=|>=|<=|\\ge|\\le)\s*([0-9x+\-*/^()._a-z\\{}]+)",
        stem,
    )
    if (
        not _FORMULA_START.search(stem)
        and eq_m
        and ("^x" in stem or r"\log" in stem or r"\sqrt" in stem or "|x" in stem)
    ):
        lhs = eq_m.group(1).replace("$", "").strip()
        try:
            norm_lhs = _normalize(lhs)
            parse_graph_expression(norm_lhs)
            return ParsedExtendedGraphEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                expression=norm_lhs,
                domain_interval=domain_interval,
            )
        except Exception:
            pass

    match = _FORMULA_START.search(stem)
    if not match:
        return ParsedExtendedGraphEvidence()
    tail = stem[match.end() :]
    end = _DELIM.search(tail)
    raw = tail[: end.start()] if end else tail
    if "," in raw and raw.count("(") == raw.count(")"):
        depth = 0
        for position, character in enumerate(raw):
            if character == "(":
                depth += 1
            elif character == ")":
                depth -= 1
            elif character == "," and depth == 0:
                raw = raw[:position]
                break
    clean_raw = raw.replace("$", "").strip()
    expression = _normalize(clean_raw.rstrip(". "))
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
        domain_interval=domain_interval,
    )


def parse_graph_family(
    stem: str, base_expression: str | None
) -> tuple[str, tuple[str, ...]] | None:
    """Return (first, others) for stems that draw several antiderivatives.

    Supports ``F_1(x)=..., F_2(x)=...`` and ``F_C(x)=g(x)+C`` with ``C=a,b,c``.
    """
    plain = stem.replace("$", "")
    items = re.findall(
        r"F_\{?\d\}?\s*\(\s*x\s*\)\s*=\s*([^,;]+?)(?=\s*(?:,|;|\s+của|\s*$))",
        plain,
    )
    if len(items) >= 2:
        normalized = [_normalize(item.strip()) for item in items]
        return normalized[0], tuple(normalized[1:])
    constants = re.search(r"C\s*=\s*([-+]?\d+(?:\s*,\s*[-+]?\d+)+)", plain)
    if constants and re.search(r"F_?C\s*\(", plain) and base_expression:
        values = [c.strip() for c in constants[1].split(",")]
        return (
            f"({base_expression})+({values[0]})",
            tuple(f"({base_expression})+({c})" for c in values[1:]),
        )
    return None
