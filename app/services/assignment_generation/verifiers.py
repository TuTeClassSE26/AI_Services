"""Answer keys come from SymPy or checkpoint rules, not from a second LLM."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from sympy import EmptySet, Poly, S, Symbol, solveset, together
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

from app.schemas.assignment_generation import (
    GeneratedEssay,
    GeneratedMcq,
    GeneratedTrueFalse,
    McqChoice,
    McqDraft,
    QuestionBlueprint,
    TrueFalseDraft,
    TrueFalseDraftWithSolution,
    TrueFalseStatement,
    VerificationStatus,
)
from app.schemas.chunk import SolutionMethod
from app.services.assignment_generation.quality_gate import NO_COMPATIBLE_CHECKER
from app.services.essay_grading.rubric_generator import GeneratedRubricResult

_X = Symbol("x")
_Y = Symbol("y")
_TRANSFORMS = standard_transformations + (implicit_multiplication_application,)
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_SUM_ROOTS = re.compile(
    r"tổng.+nghiệm.+bằng\s*(-?\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)
_PRODUCT_ROOTS = re.compile(
    r"tích.+nghiệm.+bằng\s*(-?\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)
_WEIGHT_TOLERANCE = 0.05
_POINT = re.compile(r"\(\s*(-?\d+(?:[.,]\d+)?)\s*[,;]\s*(-?\d+(?:[.,]\d+)?)\s*\)")
_RELATION = re.compile(r"<=|>=|<|>")
_MATH_ATOM = r"[0-9xyXY\*\+\-\.\(\)/]+"
_MATH_CHAIN = rf"{_MATH_ATOM}(?:\s*[+\-*/]\s*{_MATH_ATOM})*"
_EQUALS = re.compile(r"(?<![<>])=(?!=)")
_SIDE_ABOVE = re.compile(
    r"bên trên|phía trên|nửa mặt phẳng trên|"
    r"(?:nằm\s+)?trên\s+(?:cả\s+)?(?:hai\s+)?đường",
    re.IGNORECASE,
)
_SIDE_BELOW = re.compile(
    r"bên dưới|phía dưới|nửa mặt phẳng dưới|"
    r"(?:nằm\s+)?dưới\s+(?:cả\s+)?(?:hai\s+)?đường",
    re.IGNORECASE,
)
_BOTH_SIDES = re.compile(r"(trên|dưới)\s+cả\s+(?:hai|các)", re.IGNORECASE)
_EXCLUDE_BOUNDARY = re.compile(r"không\s+lấy", re.IGNORECASE)
_INCLUDE_BOUNDARY = re.compile(
    r"(?:có\s+)?lấy\s+(?:đường\s+)?biên|kể\s+cả",
    re.IGNORECASE,
)
_OPPOSITE = {">": "<", "<": ">", ">=": "<=", "<=": ">="}
_RELATION_TOLERANCE = 1e-6


def accept_mcq_unchecked(
    blueprint: QuestionBlueprint,
    draft: McqDraft,
    chunk_ids: list[str],
) -> GeneratedMcq:
    """Skip SymPy checkers; trust model_answer when present."""
    answer = _model_answer(draft)
    correct = [answer] if answer else []
    return _mcq(blueprint, draft, chunk_ids, correct, [])


def accept_true_false_unchecked(
    blueprint: QuestionBlueprint,
    draft: TrueFalseDraft | TrueFalseDraftWithSolution,
    chunk_ids: list[str],
) -> GeneratedTrueFalse:
    """No statement checker ran. Keep model verdicts and require teacher review."""
    statements = [
        TrueFalseStatement(
            id=statement.id,
            content=statement.content,
            is_correct=getattr(statement, "model_is_correct", None),
            model_is_correct=getattr(statement, "model_is_correct", None),
        )
        for statement in draft.statements
    ]
    return GeneratedTrueFalse(
        sequence=blueprint.sequence,
        stem=draft.stem,
        statements=statements,
        solution=_model_solution(draft),
        difficulty=blueprint.difficulty,
        score=blueprint.score,
        verification_status=VerificationStatus.NEEDS_REVIEW,
        reject_reasons=[NO_COMPATIBLE_CHECKER],
        retrieved_chunk_ids=list(chunk_ids),
    )


def accept_essay_unchecked(
    blueprint: QuestionBlueprint,
    stem: str,
    rubric: GeneratedRubricResult,
    chunk_ids: list[str],
) -> GeneratedEssay:
    """Skip essay reference gate; keep the generated rubric as-is."""
    return GeneratedEssay(
        sequence=blueprint.sequence,
        stem=stem,
        solution_method=rubric.solution_method,
        alternative_methods=[m for m in rubric.methods if not m.is_primary],
        final_answer=rubric.final_answer,
        common_pitfalls=list(rubric.common_pitfalls),
        review_warnings=list(rubric.review_warnings),
        difficulty=blueprint.difficulty,
        score=blueprint.score,
        verification_status=VerificationStatus.PASSED,
        reject_reasons=[],
        retrieved_chunk_ids=list(chunk_ids),
    )


def verify_mcq(
    blueprint: QuestionBlueprint,
    draft: McqDraft,
    chunk_ids: list[str],
) -> GeneratedMcq:
    """Solve an equation, or check a linear region against the choices."""
    reasons: list[str] = []
    correct: list[str] = []
    equation_match = _equation_match(draft.stem)
    if equation_match is None:
        for checker in (
            _verify_parabola_graph_choices,
            _verify_point_inequalities,
            _verify_rearranged_inequalities,
            _verify_half_plane_choices,
        ):
            checked = checker(blueprint, draft, chunk_ids)
            if checked is not None:
                return checked
        reasons.append(NO_COMPATIBLE_CHECKER)
        return _mcq(blueprint, draft, chunk_ids, correct, reasons)

    equation = _parse_matched_equation(equation_match)
    if equation is None:
        reasons.append("equation could not be parsed")
        return _mcq(blueprint, draft, chunk_ids, correct, reasons)

    parsed_choices: list[tuple[str, frozenset[float] | None]] = []
    for choice in draft.choices:
        parsed_choices.append(
            (choice.label.strip().upper(), _parse_choice_roots(choice.content))
        )
    if any(roots is None for _, roots in parsed_choices):
        reasons.append("a choice could not be parsed")
        return _mcq(blueprint, draft, chunk_ids, correct, reasons)

    root_sets = [roots for _, roots in parsed_choices if roots is not None]
    if _has_equivalent_choices(root_sets):
        reasons.append("equivalent choices")
        return _mcq(blueprint, draft, chunk_ids, correct, reasons)

    solved = _real_roots(equation)
    if solved is None:
        reasons.append("equation could not be solved over the reals")
        return _mcq(blueprint, draft, chunk_ids, correct, reasons)

    matches = [label for label, roots in parsed_choices if roots == solved]
    if len(matches) == 1:
        correct = matches
    else:
        reasons.append("no unique choice matches the solved roots")
    return _mcq(blueprint, draft, chunk_ids, correct, reasons)


def verify_true_false(
    blueprint: QuestionBlueprint,
    draft: TrueFalseDraft | TrueFalseDraftWithSolution,
    chunk_ids: list[str],
) -> GeneratedTrueFalse:
    """Judge each statement on its own. Unparsed statements stay ungraded."""
    coefficients = _quadratic_coefficients(draft.stem)
    statements: list[TrueFalseStatement] = []
    reasons: list[str] = []
    if coefficients is None:
        reasons.append(NO_COMPATIBLE_CHECKER)
    for statement in draft.statements:
        verdict = (
            None
            if coefficients is None
            else _viete_verdict(statement.content, coefficients)
        )
        if verdict is None and NO_COMPATIBLE_CHECKER not in reasons:
            reasons.append(f"statement {statement.id} could not be verified")
        statements.append(
            TrueFalseStatement(
                id=statement.id,
                content=statement.content,
                is_correct=verdict,
                model_is_correct=getattr(statement, "model_is_correct", None),
            )
        )
    status = (
        VerificationStatus.PASSED if not reasons else VerificationStatus.NEEDS_REVIEW
    )
    return GeneratedTrueFalse(
        sequence=blueprint.sequence,
        stem=draft.stem,
        statements=statements,
        solution=_model_solution(draft),
        difficulty=blueprint.difficulty,
        score=blueprint.score,
        verification_status=status,
        reject_reasons=reasons,
        retrieved_chunk_ids=list(chunk_ids),
    )


def verify_essay(
    blueprint: QuestionBlueprint,
    stem: str,
    rubric: GeneratedRubricResult,
    chunk_ids: list[str],
) -> GeneratedEssay:
    """Accept an essay only when its reference uses grader checkpoints."""
    status, reasons = check_essay_reference(rubric.solution_method, rubric.final_answer)
    return GeneratedEssay(
        sequence=blueprint.sequence,
        stem=stem,
        solution_method=rubric.solution_method,
        alternative_methods=[m for m in rubric.methods if not m.is_primary],
        final_answer=rubric.final_answer,
        common_pitfalls=list(rubric.common_pitfalls),
        review_warnings=list(rubric.review_warnings),
        difficulty=blueprint.difficulty,
        score=blueprint.score,
        verification_status=status,
        reject_reasons=reasons,
        retrieved_chunk_ids=list(chunk_ids),
    )


def check_essay_reference(
    method: SolutionMethod,
    final_answer: str,
) -> tuple[VerificationStatus, list[str]]:
    """Validate one ``SolutionMethod`` against the essay-grading checkpoint contract."""
    reasons: list[str] = []
    if not method.checkpoints:
        reasons.append("missing checkpoints")
    weights: list[float] = []
    for checkpoint in method.checkpoints:
        if not checkpoint.expected_outcome.strip():
            reasons.append(
                f"checkpoint {checkpoint.step_order} is missing expected_outcome"
            )
        if checkpoint.relative_weight is not None:
            if not 0.0 <= checkpoint.relative_weight <= 1.0:
                reasons.append(
                    f"checkpoint {checkpoint.step_order} has an invalid weight"
                )
            else:
                weights.append(checkpoint.relative_weight)
    if weights and len(weights) == len(method.checkpoints):
        if abs(sum(weights) - 1.0) > _WEIGHT_TOLERANCE:
            reasons.append("checkpoint weights do not sum to 1")
    if not final_answer.strip():
        reasons.append("missing final answer")
    reasons.extend(_half_plane_issues(method, final_answer))
    status = (
        VerificationStatus.PASSED if not reasons else VerificationStatus.NEEDS_REVIEW
    )
    return status, reasons


def unverified_essay(
    blueprint: QuestionBlueprint,
    stem: str,
    reason: str,
    chunk_ids: list[str],
) -> GeneratedEssay:
    """Return a review item when reference generation itself fails."""
    return GeneratedEssay(
        sequence=blueprint.sequence,
        stem=stem,
        solution_method=SolutionMethod(
            method_id="UNVERIFIED",
            method_name="unavailable",
            checkpoints=[],
        ),
        final_answer="",
        difficulty=blueprint.difficulty,
        score=blueprint.score,
        verification_status=VerificationStatus.NEEDS_REVIEW,
        reject_reasons=[reason],
        retrieved_chunk_ids=list(chunk_ids),
    )


def _mcq(
    blueprint: QuestionBlueprint,
    draft: McqDraft,
    chunk_ids: list[str],
    correct: list[str],
    reasons: list[str],
) -> GeneratedMcq:
    status = (
        VerificationStatus.PASSED if not reasons else VerificationStatus.NEEDS_REVIEW
    )
    return GeneratedMcq(
        sequence=blueprint.sequence,
        stem=draft.stem,
        choices=[
            McqChoice(label=choice.label.strip().upper(), content=choice.content)
            for choice in draft.choices
        ],
        correct_labels=correct,
        solution=_model_solution(draft),
        model_answer=_model_answer(draft),
        difficulty=blueprint.difficulty,
        score=blueprint.score,
        verification_status=status,
        reject_reasons=reasons,
        retrieved_chunk_ids=list(chunk_ids),
    )


def _model_solution(draft: object) -> str:
    solution = getattr(draft, "solution", "") or ""
    return solution.strip()


def _model_answer(draft: McqDraft) -> str:
    answer = getattr(draft, "model_answer", "") or ""
    return answer.strip().upper()


_QUAD_RHS = re.compile(r"(?:y|f\s*\(\s*x\s*\))\s*=\s*([^\n.;]+)", re.IGNORECASE)
_INF_BOUND = re.compile(r"^[+\-]?inf$", re.IGNORECASE)
_MONOTONE = re.compile(
    r"(đồng\s+biến|nghịch\s+biến)",
    re.IGNORECASE,
)


def _figure_payload(text: str) -> str:
    marker = "Dữ kiện trong hình"
    if marker in text:
        return text.split(marker, 1)[1]
    return text


def _parabola_coefficients(text: str) -> tuple[float, float, float] | None:
    """Read y = ax^2 + bx + c from hidden figure data or the stem."""
    payload = _figure_payload(text).replace("^", "**")
    match = _QUAD_RHS.search(payload)
    if match is None:
        return None
    try:
        expression = parse_expr(
            match.group(1),
            transformations=_TRANSFORMS,
            local_dict={"x": _X, "y": _Y},
        )
        poly = Poly(together(expression), _X)
        if poly.degree() != 2:
            return None
        a = float(poly.coeff_monomial(_X**2))
        b = float(poly.coeff_monomial(_X))
        c = float(poly.coeff_monomial(S.One))
    except Exception:
        return None
    if abs(a) < 1e-9:
        return None
    return a, b, c


def _parse_interval_bound(token: str) -> float | None:
    cleaned = token.replace("−", "-").replace("–", "-").replace("∞", "inf").strip()
    if _INF_BOUND.match(cleaned):
        return float("inf") if not cleaned.startswith("-") else float("-inf")
    try:
        return float(cleaned.replace(",", "."))
    except ValueError:
        return None


def _interval_bounds(text: str) -> list[tuple[float, float]]:
    bounds: list[tuple[float, float]] = []
    compact = text.replace("−", "-").replace("–", "-").replace("∞", "inf")
    for match in re.finditer(
        r"[\(\[]\s*([^;,)\]\s]+)\s*[;,]\s*([^;,)\]\s]+)\s*[\)\]]",
        compact,
    ):
        left = _parse_interval_bound(match.group(1))
        right = _parse_interval_bound(match.group(2))
        if left is None or right is None:
            continue
        bounds.append((left, right))
    return bounds


def _near(left: float, right: float) -> bool:
    if math.isinf(left) or math.isinf(right):
        return left == right
    return abs(left - right) <= 1e-6


def _parabola_choice_matches(
    content: str, a: float, vertex_x: float, vertex_y: float
) -> bool | None:
    point = _POINT.search(content)
    mentions_vertex = bool(re.search(r"đỉnh", content, re.IGNORECASE))
    if point is not None and (mentions_vertex or not _MONOTONE.search(content)):
        px = float(point.group(1).replace(",", "."))
        py = float(point.group(2).replace(",", "."))
        return _near(px, vertex_x) and _near(py, vertex_y)

    directions = [token.casefold() for token in _MONOTONE.findall(content)]
    intervals = _interval_bounds(content)
    if len(directions) >= 2 and len(intervals) >= 2:
        first, second = directions[0], directions[1]
        left, right = intervals[0], intervals[1]
        opens_up = a > 0
        decrease_then_increase = "nghịch" in first and "đồng" in second
        increase_then_decrease = "đồng" in first and "nghịch" in second
        if opens_up and decrease_then_increase:
            return (
                _near(left[0], float("-inf"))
                and _near(left[1], vertex_x)
                and _near(right[0], vertex_x)
                and _near(right[1], float("inf"))
            )
        if not opens_up and increase_then_decrease:
            return (
                _near(left[0], float("-inf"))
                and _near(left[1], vertex_x)
                and _near(right[0], vertex_x)
                and _near(right[1], float("inf"))
            )
        return False
    return None


def _verify_parabola_graph_choices(
    blueprint: QuestionBlueprint,
    draft: McqDraft,
    chunk_ids: list[str],
) -> GeneratedMcq | None:
    """Grade vertex and monotonicity items against a quadratic in the figure data."""
    coefficients = _parabola_coefficients(draft.stem)
    if coefficients is None:
        return None
    a, b, c = coefficients
    vertex_x = -b / (2 * a)
    vertex_y = a * vertex_x * vertex_x + b * vertex_x + c
    verdicts = [
        _parabola_choice_matches(choice.content, a, vertex_x, vertex_y)
        for choice in draft.choices
    ]
    if all(verdict is None for verdict in verdicts):
        return None
    matches = [
        choice.label.strip().upper()
        for choice, verdict in zip(draft.choices, verdicts, strict=True)
        if verdict
    ]
    if len(matches) == 1:
        return _mcq(blueprint, draft, chunk_ids, matches, [])
    return _mcq(
        blueprint,
        draft,
        chunk_ids,
        [],
        ["no unique parabola graph choice"],
    )


def _verify_point_inequalities(
    blueprint: QuestionBlueprint,
    draft: McqDraft,
    chunk_ids: list[str],
) -> GeneratedMcq | None:
    """Grade a point-choice item against every linear inequality in the stem."""
    constraints = _linear_constraints(draft.stem)
    if not constraints:
        return None
    points = [_choice_point(choice.content) for choice in draft.choices]
    if any(point is None for point in points):
        return None

    matches = [
        choice.label.strip().upper()
        for choice, point in zip(draft.choices, points, strict=True)
        if point is not None
        and all(_satisfies(diff, op, point) for diff, op in constraints)
    ]
    return _finish_region_choice(
        blueprint,
        draft,
        chunk_ids,
        matches,
        equivalent=False,
    )


def _finish_region_choice(
    blueprint: QuestionBlueprint,
    draft: McqDraft,
    chunk_ids: list[str],
    matches: list[str],
    *,
    equivalent: bool,
) -> GeneratedMcq:
    if equivalent:
        return _mcq(blueprint, draft, chunk_ids, [], ["equivalent choices"])
    reasons: list[str] = []
    correct: list[str] = []
    if len(matches) == 1:
        correct = matches
        answer = _model_answer(draft)
        if answer and answer not in correct:
            reasons.append("model answer disagrees with checked key")
    else:
        reasons.append("no unique choice satisfies the inequalities")
    return _mcq(blueprint, draft, chunk_ids, correct, reasons)


def _verify_rearranged_inequalities(
    blueprint: QuestionBlueprint,
    draft: McqDraft,
    chunk_ids: list[str],
) -> GeneratedMcq | None:
    """Grade choices that restate the stem's linear inequalities."""
    stem = _closed_linear_system(draft.stem)
    if stem is None:
        return None
    stem_key = _bundle_key(stem)
    if stem_key is None:
        return None
    regions: list[tuple[str, tuple[object, ...]]] = []
    for choice in draft.choices:
        constraints = _closed_linear_system(choice.content)
        if constraints is None or len(constraints) != len(stem):
            return None
        key = _bundle_key(constraints)
        if key is None:
            return None
        regions.append((choice.label.strip().upper(), key))
    equivalent = _has_duplicate([key for _, key in regions])
    matches = [label for label, key in regions if key == stem_key]
    return _finish_region_choice(
        blueprint,
        draft,
        chunk_ids,
        matches,
        equivalent=equivalent,
    )


def _verify_half_plane_choices(
    blueprint: QuestionBlueprint,
    draft: McqDraft,
    chunk_ids: list[str],
) -> GeneratedMcq | None:
    """Grade choices that name the side of each boundary line."""
    constraints = _linear_constraints(draft.stem)
    if not constraints:
        return None
    stem_regions: list[tuple[tuple[str, ...], str]] = []
    for diff, op in constraints:
        side = _half_plane_side(diff, op)
        key = _line_key(diff)
        if side is None or key is None:
            return None
        stem_regions.append((key, side))
    parsed: list[tuple[str, frozenset[tuple[tuple[str, ...], str]]]] = []
    for choice in draft.choices:
        regions = _choice_regions(choice.content)
        if regions is None:
            return None
        parsed.append((choice.label.strip().upper(), frozenset(regions)))
    equivalent = _has_duplicate([regions for _, regions in parsed])
    stem_set = frozenset(stem_regions)
    matches = [label for label, regions in parsed if regions == stem_set]
    return _finish_region_choice(
        blueprint,
        draft,
        chunk_ids,
        matches,
        equivalent=equivalent,
    )


def _choice_regions(content: str) -> list[tuple[tuple[str, ...], str]] | None:
    source = _inequality_source(content)
    equations = _equation_keys(source)
    if not equations:
        return None
    both = _BOTH_SIDES.search(source)
    if both is not None:
        if len(equations) < 2:
            return None
        side = "above" if both.group(1).lower() == "trên" else "below"
        return [(key, side) for key in equations]
    regions: list[tuple[tuple[str, ...], str]] = []
    clauses = [part for part in re.split(r"\s+và\s+", source) if part.strip()]
    for clause in clauses:
        clause_side = _stated_side(clause)
        keys = _equation_keys(clause)
        if clause_side is None or not keys:
            return None
        regions.extend((key, clause_side) for key in keys)
    return regions or None


def _has_duplicate(items: list[object]) -> bool:
    seen: list[object] = []
    for item in items:
        if item in seen:
            return True
        seen.append(item)
    return False


def _closed_linear_system(text: str) -> list[tuple[object, str]] | None:
    source = _inequality_source(text)
    sides = _constraint_sides(source)
    constraints = _linear_constraints(text)
    if not sides or len(constraints) != len(sides):
        return None
    return constraints


def _bundle_key(
    constraints: list[tuple[object, str]],
) -> tuple[tuple[tuple[str, ...], str], ...] | None:
    keys: list[tuple[tuple[str, ...], str]] = []
    for diff, op in constraints:
        key = _region_key(diff, op)
        if key is None:
            return None
        keys.append(key)
    return tuple(sorted(keys))


def _linear_constraints(text: str) -> list[tuple[object, str]]:
    source = _inequality_source(text)
    constraints: list[tuple[object, str]] = []
    symbols: set[Symbol] = set()
    for lhs, op, rhs in _constraint_sides(source):
        parsed = _parse_linear_constraint(lhs, op, rhs)
        if parsed is None:
            continue
        diff, parsed_op, used = parsed
        constraints.append((diff, parsed_op))
        symbols.update(used)
    if _X not in symbols or _Y not in symbols:
        return []
    return constraints


def _constraint_sides(source: str) -> list[tuple[str, str, str]]:
    relations = list(_RELATION.finditer(source))
    sides: list[tuple[str, str, str]] = []
    for index, relation in enumerate(relations):
        lhs = _trim_clause(_edge_math(source[: relation.start()], trailing=True))
        next_start = (
            relations[index + 1].start() if index + 1 < len(relations) else len(source)
        )
        rhs = _trim_clause(
            _edge_math(source[relation.end() : next_start], trailing=False)
        )
        if lhs and rhs:
            sides.append((lhs, relation.group(), rhs))
    return sides


def _trim_clause(text: str) -> str:
    """Drop sentence punctuation glued on after the dollar signs are removed."""
    return text.strip().strip(".;,")


def _edge_math(text: str, *, trailing: bool) -> str:
    pattern = _MATH_CHAIN + r"\s*$" if trailing else r"^\s*" + _MATH_CHAIN
    match = re.search(pattern, text) if trailing else re.match(pattern, text)
    return match.group(0).strip() if match else ""


def _inequality_source(text: str) -> str:
    prepared = text.replace("$", "")
    prepared = prepared.replace(r"\(", " ").replace(r"\)", " ")
    prepared = re.sub(r"\\(?:left|right)", " ", prepared)
    prepared = re.sub(r"\\begin\{cases\}|\\end\{cases\}", " ", prepared)
    prepared = prepared.replace("\\\\", " ")
    prepared = prepared.replace("\\leq", "<=").replace("\\le", "<=")
    prepared = prepared.replace("\\geq", ">=").replace("\\ge", ">=")
    prepared = prepared.replace("≤", "<=").replace("≥", ">=")
    prepared = prepared.replace("\\cdot", "*").replace("\\times", "*")
    prepared = _fold_constant_powers(prepared)
    prepared = prepared.replace("\\dfrac", "\\frac")
    return re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", prepared)


def _fold_constant_powers(text: str) -> str:
    """Turn a constant power such as ``2^{2}`` into its integer value."""

    def replace(match: re.Match[str]) -> str:
        exponent = int(match.group(2))
        if exponent > 8:
            return match.group(0)
        return str(int(match.group(1)) ** exponent)

    folded = re.sub(r"(\d+)\s*\^\s*\{\s*(\d+)\s*\}", replace, text)
    return re.sub(r"(\d+)\s*\^\s*(\d+)", replace, folded)


def _region_key(diff: object, op: str) -> tuple[tuple[str, ...], str] | None:
    try:
        polynomial = Poly(together(diff), _X, _Y)
        primitive = polynomial.primitive()[1]
    except Exception:
        return None
    if not primitive.coeffs():
        return None
    if primitive.coeffs()[0] < 0:
        try:
            primitive = Poly(-primitive.as_expr(), _X, _Y)
        except Exception:
            return None
        op = _OPPOSITE[op]
    coeffs = tuple(str(coefficient) for coefficient in primitive.coeffs())
    return coeffs, op


def _line_key(diff: object) -> tuple[str, ...] | None:
    key = _region_key(diff, ">")
    if key is None:
        return None
    return key[0]


def _half_plane_side(diff: object, op: str) -> str | None:
    coefficient = diff.coeff(_Y)  # type: ignore[attr-defined]
    if coefficient == 0:
        return None
    above = (op in {">", ">="}) == (coefficient > 0)
    return "above" if above else "below"


def _equation_keys(text: str) -> list[tuple[str, ...]]:
    source = _inequality_source(text)
    keys: list[tuple[str, ...]] = []
    for match in _EQUALS.finditer(source):
        lhs = _trim_clause(_edge_math(source[: match.start()], trailing=True))
        rhs = _trim_clause(_edge_math(source[match.end() :], trailing=False))
        parsed = _parse_linear_constraint(lhs, "=", rhs)
        if parsed is None:
            continue
        key = _line_key(parsed[0])
        if key is not None:
            keys.append(key)
    return keys


def _stated_side(text: str) -> str | None:
    above = _SIDE_ABOVE.search(text) is not None
    below = _SIDE_BELOW.search(text) is not None
    if above == below:
        return None
    return "above" if above else "below"


def _stated_inclusion(text: str) -> bool | None:
    if _EXCLUDE_BOUNDARY.search(text):
        return False
    if _INCLUDE_BOUNDARY.search(text):
        return True
    return None


def _parse_linear_constraint(
    lhs: str,
    op: str,
    rhs: str,
) -> tuple[object, str, set[Symbol]] | None:
    try:
        left = parse_expr(
            lhs,
            transformations=_TRANSFORMS,
            local_dict={"x": _X, "y": _Y},
        )
        right = parse_expr(
            rhs,
            transformations=_TRANSFORMS,
            local_dict={"x": _X, "y": _Y},
        )
        diff = left - right
        polynomial = Poly(diff, _X, _Y)
    except Exception:
        return None
    if polynomial.total_degree() > 1:
        return None
    used = set(polynomial.free_symbols)
    if not used or not used <= {_X, _Y}:
        return None
    return diff, op, used


def _choice_point(content: str) -> tuple[float, float] | None:
    matches = _POINT.findall(content)
    if len(matches) != 1:
        return None
    x_text, y_text = matches[0]
    return float(x_text.replace(",", ".")), float(y_text.replace(",", "."))


def _satisfies(diff: object, op: str, point: tuple[float, float]) -> bool:
    value = float(diff.subs({_X: point[0], _Y: point[1]}))  # type: ignore[attr-defined]
    if op == "<":
        return value < -_RELATION_TOLERANCE
    if op == ">":
        return value > _RELATION_TOLERANCE
    if op == "<=":
        return value <= _RELATION_TOLERANCE
    return value >= -_RELATION_TOLERANCE


@dataclass(frozen=True, slots=True)
class _InequalityFact:
    diff: object
    op: str
    key: tuple[str, ...]


def _inequality_facts(text: str) -> list[_InequalityFact]:
    facts: list[_InequalityFact] = []
    for diff, op in _linear_constraints(text):
        key = _line_key(diff)
        if key is None:
            continue
        facts.append(_InequalityFact(diff, op, key))
    return facts


def _half_plane_issues(method: SolutionMethod, final_answer: str) -> list[str]:
    texts = [checkpoint.expected_outcome for checkpoint in method.checkpoints]
    texts.append(final_answer)
    grouped = [_inequality_facts(text) for text in texts]
    facts = [fact for group in grouped for fact in group]
    if not facts:
        return []
    reasons: list[str] = []
    if _side_conflict(texts, grouped, facts):
        reasons.append("half-plane side contradicts the inequality")
    if _boundary_conflict(texts, grouped, facts):
        reasons.append("boundary inclusion contradicts the inequality")
    return reasons


def _statement_clauses(text: str) -> list[str]:
    if re.search(r"cả\s+(?:hai|các)", text, re.IGNORECASE):
        return [text]
    parts = re.split(r"\s+và\s+|[.;]", text)
    clauses = [part.strip() for part in parts if part.strip()]
    return clauses or [text]


def _facts_for_clause(
    text: str,
    clause: str,
    local: list[_InequalityFact],
    facts: list[_InequalityFact],
) -> list[_InequalityFact]:
    named = _equation_keys(clause)
    if not named and clause != text:
        named = _equation_keys(text)
    if named:
        return [fact for fact in facts if fact.key in named]
    if len({fact.key for fact in local}) == 1:
        return local
    if len({fact.key for fact in facts}) == 1:
        return facts
    return []


def _side_conflict(
    texts: list[str],
    grouped: list[list[_InequalityFact]],
    facts: list[_InequalityFact],
) -> bool:
    for index, text in enumerate(texts):
        for clause in _statement_clauses(text):
            side = _stated_side(clause)
            if side is None:
                continue
            targets = _facts_for_clause(text, clause, grouped[index], facts)
            for fact in targets:
                expected = _half_plane_side(fact.diff, fact.op)
                if expected is not None and expected != side:
                    return True
    return False


def _boundary_conflict(
    texts: list[str],
    grouped: list[list[_InequalityFact]],
    facts: list[_InequalityFact],
) -> bool:
    for index, text in enumerate(texts):
        for clause in _statement_clauses(text):
            inclusion = _stated_inclusion(clause)
            if inclusion is None:
                continue
            targets = _facts_for_clause(text, clause, grouped[index], facts)
            for fact in targets:
                if (fact.op in {"<=", ">="}) != inclusion:
                    return True
    return False


def _equation_match(text: str) -> re.Match[str] | None:
    return re.search(r"([0-9xX\*\+\-\.\(\)\s]+)=\s*0", _prepare_math(text))


def _parse_matched_equation(match: re.Match[str]):
    try:
        return parse_expr(
            match.group(1),
            transformations=_TRANSFORMS,
            local_dict={"x": _X},
        )
    except Exception:
        return None


def _parse_real_equation(text: str):
    match = _equation_match(text)
    if match is None:
        return None
    return _parse_matched_equation(match)


def _quadratic_coefficients(text: str) -> tuple[float, float, float] | None:
    expression = _parse_real_equation(text)
    if expression is None:
        return None
    try:
        polynomial = Poly(expression, _X)
    except Exception:
        return None
    if polynomial.degree() != 2:
        return None
    coefficients = polynomial.all_coeffs()
    if len(coefficients) != 3:
        return None
    leading, linear, constant = (float(value) for value in coefficients)
    if abs(leading) < 1e-9:
        return None
    return leading, linear, constant


def _viete_verdict(
    content: str, coefficients: tuple[float, float, float]
) -> bool | None:
    leading, linear, constant = coefficients
    root_sum = -linear / leading
    root_product = constant / leading
    normalized = content.replace(",", ".")
    sum_match = _SUM_ROOTS.search(normalized)
    if sum_match is not None:
        return abs(root_sum - float(sum_match.group(1))) < 1e-6
    product_match = _PRODUCT_ROOTS.search(normalized)
    if product_match is not None:
        return abs(root_product - float(product_match.group(1))) < 1e-6
    return None


def _real_roots(expression) -> frozenset[float] | None:
    try:
        solutions = solveset(expression, _X, domain=S.Reals)
    except Exception:
        return None
    if solutions == EmptySet:
        return frozenset()
    if not getattr(solutions, "is_FiniteSet", False):
        return None
    try:
        return frozenset(round(float(value), 6) for value in solutions)
    except TypeError:
        return None


def _parse_choice_roots(content: str) -> frozenset[float] | None:
    lowered = content.lower()
    if "vô nghiệm" in lowered or "vo nghiem" in lowered:
        return frozenset()
    numbers = _NUMBER.findall(content.replace(",", " "))
    if not numbers:
        return None
    return frozenset(round(float(number), 6) for number in numbers)


def _has_equivalent_choices(root_sets: list[frozenset[float]]) -> bool:
    return len(root_sets) != len(set(root_sets))


def _prepare_math(text: str) -> str:
    prepared = text.replace("$", "")
    prepared = prepared.replace("²", "**2").replace("³", "**3")
    prepared = re.sub(r"\^\{(\d+)\}", r"**\1", prepared)
    prepared = prepared.replace("^", "**")
    prepared = prepared.replace("\\cdot", "*").replace("\\times", "*")
    prepared = prepared.replace("{", "").replace("}", "")
    return prepared
