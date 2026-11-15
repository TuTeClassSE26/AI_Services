"""Small deterministic checks for claims the verifier has mis-labeled."""

from __future__ import annotations

import ast
import math
import re

ESSAY_NUMERIC_MISMATCH = "essay_numeric_mismatch"
_APPROX_TOLERANCE = 0.05
_TRIG_APPROX_TOLERANCE = 0.01

_TRIG_COMPARE = re.compile(
    r"\\?(sin|cos|tan)\s*"
    r"([+-]?\d+(?:[.,]\d+)?)\s*"
    r"(?:\^\\circ|\\circ|°)?\s*"
    r"(<=|>=|<|>|=|≈|\\approx|\\leq|\\geq|\\le|\\ge)\s*"
    r"([+-]?(?:\d+(?:[.,]\d+)?|\\d?frac\{[^{}]+\}\{[^{}]+\}))",
    re.IGNORECASE,
)
_VECTOR_DEF = re.compile(
    r"\\(?:vec|overrightarrow)\s*\{?\s*([A-Za-z])\s*\}?\s*=\s*"
    r"\(\s*([+-]?\d+(?:[.,]\d+)?)\s*[;,]\s*([+-]?\d+(?:[.,]\d+)?)\s*\)"
)
_DOT_CLAIM = re.compile(
    r"\\(?:vec|overrightarrow)\s*\{?\s*([A-Za-z])\s*\}?\s*"
    r"\\cdot\s*"
    r"\\(?:vec|overrightarrow)\s*\{?\s*([A-Za-z])\s*\}?\s*"
    r"=\s*([+-]?\d+(?:[.,]\d+)?)"
)
_APPROX_SPLIT = re.compile(r"\\approx|≈")
_NUMBER = re.compile(r"[+-]?\d+(?:[.,]\d+)?")


def judge_true_false_statement(content: str) -> bool | None:
    """Return True/False for a trig comparison or a coordinate-vector claim.

    Other statements stay None so the model verdict is kept.
    """
    text = content.replace("{,}", ".")
    vector = _judge_vector(text)
    if vector is not None:
        return vector
    return _judge_trig(text)


def approx_values_mismatch(answer: str) -> bool:
    """True when a readable ``expression ≈ number`` is off by more than 0.05."""
    text = (answer or "").replace("{,}", ".")
    for match in _APPROX_SPLIT.finditer(text):
        left = text[: match.start()]
        separator = max(left.rfind("="), left.rfind("\n"), left.rfind("$"))
        expr = left[separator + 1 :]
        number_match = _NUMBER.match(text[match.end() :].lstrip())
        if number_match is None:
            continue
        claimed = _parse_number(number_match.group(0))
        value = _eval_latex_expr(expr)
        if claimed is None or value is None:
            continue
        if abs(value - claimed) > _APPROX_TOLERANCE:
            return True
    return False


def _judge_trig(text: str) -> bool | None:
    matches = list(_TRIG_COMPARE.finditer(text))
    if len(matches) != 1:
        return None
    name, degrees, operator, raw_number = matches[0].groups()
    angle = _parse_number(degrees)
    claimed = _parse_number(raw_number)
    if angle is None or claimed is None:
        return None
    value = {
        "sin": math.sin,
        "cos": math.cos,
        "tan": math.tan,
    }[
        name.lower()
    ](math.radians(angle))
    return _compare(value, operator, claimed, approx=_TRIG_APPROX_TOLERANCE)


def _judge_vector(text: str) -> bool | None:
    vectors = {
        name.lower(): (_parse_number(x_text), _parse_number(y_text))
        for name, x_text, y_text in _VECTOR_DEF.findall(text)
    }
    if any(x is None or y is None for x, y in vectors.values()):
        return None
    dots = list(_DOT_CLAIM.finditer(text))
    if len(dots) == 1:
        left, right, raw_number = dots[0].groups()
        claimed = _parse_number(raw_number)
        product = _dot(vectors, left, right)
        if claimed is None or product is None:
            return None
        return abs(product - claimed) <= 1e-6
    if dots:
        return None
    if "vuông góc" not in text.lower() or len(vectors) != 2:
        return None
    first, second = vectors.values()
    assert first[0] is not None and first[1] is not None
    assert second[0] is not None and second[1] is not None
    return abs(first[0] * second[0] + first[1] * second[1]) <= 1e-6


def _dot(
    vectors: dict[str, tuple[float | None, float | None]],
    left: str,
    right: str,
) -> float | None:
    a = vectors.get(left.lower())
    b = vectors.get(right.lower())
    if a is None or b is None or None in a or None in b:
        return None
    assert a[0] is not None and a[1] is not None
    assert b[0] is not None and b[1] is not None
    return a[0] * b[0] + a[1] * b[1]


def _compare(value: float, operator: str, claimed: float, *, approx: float) -> bool:
    op = operator.replace(" ", "")
    if op in {"=", r"\approx", "≈"}:
        tolerance = approx if op != "=" else 1e-6
        return abs(value - claimed) <= tolerance
    if op in {"<", r"\le", r"\leq", "<="}:
        if op == "<":
            return value < claimed
        return value <= claimed + 1e-9
    if op in {">", r"\ge", r"\geq", ">="}:
        if op == ">":
            return value > claimed
        return value >= claimed - 1e-9
    return False


def _parse_number(raw: str) -> float | None:
    text = raw.strip().replace("{,}", ".").replace(",", ".")
    fraction = re.fullmatch(
        r"\\d?frac\{([+-]?\d+(?:\.\d+)?)\}\{([+-]?\d+(?:\.\d+)?)\}",
        text,
    )
    if fraction:
        denominator = float(fraction.group(2))
        if denominator == 0:
            return None
        return float(fraction.group(1)) / denominator
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text):
        return float(text)
    return None


def _eval_latex_expr(expr: str) -> float | None:
    try:
        python = _latex_to_python(expr)
        tree = ast.parse(python, mode="eval")
        return float(_eval_node(tree.body))
    except (SyntaxError, ValueError, ZeroDivisionError, TypeError):
        return None


def _latex_to_python(expr: str) -> str:
    text = expr.replace("{,}", ".").replace(",", ".")
    text = text.replace(r"\left", "").replace(r"\right", "")
    text = text.replace(r"\cdot", "*").replace(r"\times", "*")
    text = re.sub(
        r"\\(sin|cos|tan)\s*([+-]?\d+(?:\.\d+)?)\s*(?:\^\\circ|\\circ|°)?",
        r"\1(\2)",
        text,
        flags=re.IGNORECASE,
    )
    text = _replace_binary_command(text, ("dfrac", "frac"))
    text = _replace_unary_command(text, "sqrt")
    text = re.sub(r"(\d)\s*(sin|cos|tan|sqrt)\(", r"\1*\2(", text)
    text = text.replace(r"^\circ", "").replace(r"\circ", "").replace("°", "")
    if re.search(r"\\[A-Za-z]+", text):
        raise ValueError(text)
    leftover = re.sub(r"\b(sin|cos|tan|sqrt)\b", "", text)
    if re.search(r"[A-Za-z]", leftover):
        raise ValueError(text)
    return text


def _replace_binary_command(text: str, names: tuple[str, ...]) -> str:
    changed = True
    while changed:
        changed = False
        for name in names:
            marker = "\\" + name + "{"
            start = text.find(marker)
            if start < 0:
                continue
            first = _balanced_brace(text, start + len(marker) - 1)
            second_open = None if first is None else first[1] + 1
            if (
                first is None
                or second_open is None
                or second_open >= len(text)
                or text[second_open] != "{"
            ):
                raise ValueError(text)
            second = _balanced_brace(text, second_open)
            if second is None:
                raise ValueError(text)
            text = (
                text[:start] + f"(({first[0]})/({second[0]}))" + text[second[1] + 1 :]
            )
            changed = True
            break
    return text


def _replace_unary_command(text: str, name: str) -> str:
    marker = "\\" + name + "{"
    while marker in text:
        start = text.find(marker)
        body = _balanced_brace(text, start + len(marker) - 1)
        if body is None:
            raise ValueError(text)
        text = text[:start] + f"sqrt({body[0]})" + text[body[1] + 1 :]
    return text


def _balanced_brace(text: str, open_at: int) -> tuple[str, int] | None:
    if open_at >= len(text) or text[open_at] != "{":
        return None
    depth = 0
    for index in range(open_at, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[open_at + 1 : index], index
    return None


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval_node(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and isinstance(
        node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)
    ):
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if right == 0:
            raise ZeroDivisionError
        return left / right
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in {"sin", "cos", "tan", "sqrt"}
        and len(node.args) == 1
        and not node.keywords
    ):
        argument = _eval_node(node.args[0])
        if node.func.id == "sqrt":
            if argument < 0:
                raise ValueError(argument)
            return math.sqrt(argument)
        return {
            "sin": math.sin,
            "cos": math.cos,
            "tan": math.tan,
        }[
            node.func.id
        ](math.radians(argument))
    raise ValueError(ast.dump(node))
