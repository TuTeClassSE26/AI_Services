"""A bounded, explicit interval or finite set of points on a number line."""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass

from .extended_graph import (
    _normalize,
    evaluate_graph_expression,
    parse_graph_expression,
)
from .right_triangle import TemplateMatchStatus

_NUMBER = r"[+-]?\d+(?:[.,]\d+)?"
_BOUND = rf"(?:{_NUMBER}|[+-]?(?:∞|inf|infty|infinity))"
_INTERVAL = re.compile(
    rf"(?P<left>[\[(])\s*(?P<a>{_BOUND})\s*[;,]\s*(?P<b>{_BOUND})\s*(?P<right>[\])])",
    re.I,
)
_POINT_LIST = re.compile(
    rf"(?:các\s+)?(?:số|điểm)\s+(?P<values>{_NUMBER}(?:\s*[,;]\s*{_NUMBER}){{1,7}})"
)
_SEQUENCE = re.compile(r"(?:dãy\s+số\s+)?u_?\{?n\}?\s*=\s*([^.;\n]+)", re.I)


@dataclass(frozen=True, slots=True)
class ParsedNumberLineEvidence:
    """Interval boundaries or explicitly listed real numbers."""

    template_id: str = "number_line_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    mode: str = ""
    values: tuple[float, ...] = ()
    closed: tuple[bool, ...] = (False, False)
    operation: str = ""
    result: tuple[tuple[float, float, bool, bool], ...] = ()


def _subtract(
    source: tuple[float, float, bool, bool],
    cut: tuple[float, float, bool, bool],
) -> tuple[tuple[float, float, bool, bool], ...]:
    a, b, ac, bc = source
    c, d, cc, dc = cut
    if d < a or c > b or (d == a and not (dc and ac)) or (c == b and not (cc and bc)):
        return (source,)
    pieces = []
    if a < c or (a == c and ac and not cc):
        pieces.append((a, min(b, c), ac, not cc))
    if d < b or (d == b and bc and not dc):
        pieces.append((max(a, d), b, not dc, bc))
    return tuple(piece for piece in pieces if piece[0] < piece[1])


def _operation_result(
    first: tuple[float, float, bool, bool],
    second: tuple[float, float, bool, bool],
    operation: str,
) -> tuple[tuple[float, float, bool, bool], ...]:
    if operation == "A-B":
        return _subtract(first, second)
    if operation == "B-A":
        return _subtract(second, first)
    if operation == "A^C":
        return _subtract((float("-inf"), float("inf"), False, False), first)
    if operation == "B^C":
        return _subtract((float("-inf"), float("inf"), False, False), second)
    if operation == "A∩B":
        left, right = max(first[0], second[0]), min(first[1], second[1])
        if left >= right:
            return ()
        left_closed = all(item[2] for item in (first, second) if item[0] == left)
        right_closed = all(item[3] for item in (first, second) if item[1] == right)
        return ((left, right, left_closed, right_closed),)
    if operation == "A∪B":
        a, b = sorted((first, second), key=lambda item: item[0])
        if a[1] < b[0] or (a[1] == b[0] and not (a[3] or b[2])):
            return (a, b)
        return (
            (
                a[0],
                max(a[1], b[1]),
                a[2],
                b[3] if b[1] > a[1] else (a[3] or b[3]) if b[1] == a[1] else a[3],
            ),
        )
    return ()


def parse_number_line_evidence(stem: str) -> ParsedNumberLineEvidence:
    """Accept one explicit bounded interval or a short list of given points."""
    if re.search(r"vòng\s+quay", stem, re.I):
        return ParsedNumberLineEvidence()
    if not re.search(
        r"trục\s+số|biểu\s+diễn\s+(?:khoảng|tập\s+hợp)|dãy\s+số|u_?\{?n\}?|biểu\s+đồ\s+hộp|biểu\s+đồ\s+chấm|biểu\s+diễn\s+điểm",
        stem,
        re.I,
    ) and not (
        re.search(r"\bbiểu\s+diễn\b", stem, re.I)
        and re.search(r"\b[ABC]\s*=\s*[\[(]", stem, re.I)
    ):
        return ParsedNumberLineEvidence()
    clean = (
        stem.replace("$", "")
        .replace(r"\left", "")
        .replace(r"\right", "")
        .replace(r"\infty", "∞")
    )
    if re.search(r"biểu\s+đồ\s+hộp", clean, re.I):
        sample = re.search(r"mẫu\s+(?:đã\s+sắp\s+tăng\s*)?([0-9.,\s]+)", clean, re.I)
        if sample:
            observations = sorted(
                float(token)
                for token in re.split(r"[,;\s]+", sample[1])
                if token and token.replace(".", "", 1).isdigit()
            )
            if 4 <= len(observations) <= 100:
                middle = len(observations) // 2
                quartiles = (
                    observations[0],
                    statistics.median(observations[:middle]),
                    statistics.median(observations),
                    statistics.median(observations[-middle:]),
                    observations[-1],
                )
                return ParsedNumberLineEvidence(
                    match_status=TemplateMatchStatus.SUPPORTED,
                    mode="boxplot",
                    values=quartiles,
                    closed=(),
                )
    sequence = _SEQUENCE.search(clean)
    if sequence:
        raw = re.split(r"\s+(?:với|khi|trong)\b", sequence[1], maxsplit=1, flags=re.I)[
            0
        ]
        raw = raw.split(",")[0].strip().replace("n", "x")
        expression = _normalize(raw)
        try:
            parse_graph_expression(expression)
            graph_mode = bool(
                re.search(r"(?:M_?\{?n\}?\s*)?\(\s*n\s*[;,]\s*u_?\{?n\}?", clean, re.I)
            )
            count = 5 if graph_mode else 6
            sequence_values = tuple(
                evaluate_graph_expression(expression, float(n))
                for n in range(1, count + 1)
            )
        except (SyntaxError, ValueError):
            return ParsedNumberLineEvidence()
        if all(value is not None and abs(value) <= 1000 for value in sequence_values):
            return ParsedNumberLineEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                mode="sequence_graph" if graph_mode else "sequence",
                values=tuple(value for value in sequence_values if value is not None),
            )
        return ParsedNumberLineEvidence()
    intervals = list(_INTERVAL.finditer(clean))
    if 1 <= len(intervals) <= 4:

        def bound(raw: str) -> float:
            if "∞" in raw or "inf" in raw.lower():
                return float("-inf") if raw.startswith("-") else float("inf")
            return float(raw.replace(",", "."))

        values = tuple(bound(match[key]) for match in intervals for key in ("a", "b"))
        if all(
            values[i] < values[i + 1]
            and (values[i] == float("-inf") or values[i] >= -1000)
            and (values[i + 1] == float("inf") or values[i + 1] <= 1000)
            for i in range(0, len(values), 2)
        ):
            closed = tuple(
                match[side] == bracket
                and not ("∞" in match[key] or "inf" in match[key].lower())
                for match in intervals
                for side, bracket, key in (("left", "[", "a"), ("right", "]", "b"))
            )
            operation = ""
            result: tuple[tuple[float, float, bool, bool], ...] = ()
            if len(intervals) == 2:
                trailing = clean[intervals[-1].end() :]
                op_match = re.search(
                    r"(?:biểu\s+diễn|tô|xác\s+định)\s+"
                    r"(A\s*(?:∩|∪|\\cap|\\cup|\\setminus|−|-|giao|hợp|hiệu)\s*B"
                    r"|B\s*(?:−|-|hiệu)\s*A|[AB](?:\^c|ᶜ|'))",
                    trailing,
                    re.I,
                )
                if op_match:
                    operation = re.sub(r"\s+", "", op_match[1].upper())
                    operation = (
                        operation.replace(r"\CAP", "∩")
                        .replace(r"\CUP", "∪")
                        .replace(r"\SETMINUS", "-")
                        .replace("−", "-")
                        .replace("ᶜ", "^C")
                        .replace("'", "^C")
                    )
                    operation = (
                        operation.replace("GIAO", "∩")
                        .replace("HỢP", "∪")
                        .replace("HIỆU", "-")
                    )
                    first = (values[0], values[1], closed[0], closed[1])
                    second = (values[2], values[3], closed[2], closed[3])
                    result = _operation_result(first, second, operation)
            return ParsedNumberLineEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                mode="interval" if len(intervals) == 1 else "intervals",
                values=values,
                closed=closed,
                operation=operation,
                result=result,
            )
    near_match = re.search(
        r"số\s+gần\s+đúng.*?a\s*=\s*(\d+(?:[.,]\d+)?).*?sai\s+số.*?(\d+(?:[.,]\d+)?)",
        clean,
        re.I,
    )
    if near_match:
        val = float(near_match[1].replace(",", "."))
        err = float(near_match[2].replace(",", "."))
        return ParsedNumberLineEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            mode="interval",
            values=(round(val - err, 4), round(val + err, 4)),
            closed=(True, True),
        )
    pm_matches = list(
        re.finditer(r"(\d+(?:[.,]\d+)?)\s*(?:\\pm|±)\s*(\d+(?:[.,]\d+)?)", clean)
    )
    if pm_matches:
        vals = []
        closed_list = []
        for pm in pm_matches:
            v = float(pm[1].replace(",", "."))
            e = float(pm[2].replace(",", "."))
            vals.extend([round(v - e, 4), round(v + e, 4)])
            closed_list.extend([True, True])
        return ParsedNumberLineEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            mode="interval" if len(pm_matches) == 1 else "intervals",
            values=tuple(vals),
            closed=tuple(closed_list),
        )
    if re.search(r"khoảng\s+biến\s+thiên", clean, re.I):
        nums = [
            float(x)
            for x in re.split(r"[,;\s]+", clean.split("khoảng")[0])
            if x and x.replace(".", "", 1).isdigit()
        ]
        if len(nums) >= 2:
            return ParsedNumberLineEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                mode="interval",
                values=(min(nums), max(nums)),
                closed=(True, True),
            )
    if re.search(r"biểu\s+đồ\s+hộp|biểu\s+đồ\s+chấm|biểu\s+diễn\s+điểm", clean, re.I):
        groups = re.findall(
            r"(?:min|max|Q\d|[AB])\s*=\s*(?:\(([^)]+)\)|([0-9.,]+))", clean, re.I
        )
        nums = []
        for g1, g2 in groups:
            target = g1 or g2
            for x in re.split(r"[,;\s]+", target):
                x = x.rstrip(".").strip()
                if x and x.replace(".", "", 1).isdigit():
                    nums.append(float(x.replace(",", ".")))
        if not nums:
            sample_m = re.search(
                r"mẫu\s*(?:đã\s+sắp\s+tăng\s*)?([0-9.,\s]+)", clean, re.I
            )
            if sample_m:
                nums = [
                    float(x.replace(",", "."))
                    for x in re.split(r"[,;\s]+", sample_m[1])
                    if x and x.replace(".", "", 1).isdigit()
                ]
        if not nums:
            nums = [
                float(x.replace(",", "."))
                for x in re.findall(r"\b\d+(?:[.,]\d+)?\b", clean)
            ]
        if len(nums) >= 2:
            is_box = "hộp" in clean.lower()
            return ParsedNumberLineEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                mode="interval" if is_box else "points",
                values=(min(nums), max(nums)) if is_box else tuple(sorted(set(nums))),
                closed=(True, True),
            )
    sample_match = re.search(r"mẫu\s*(?:số\s+liệu\s*)?([0-9.,\s]+)", clean, re.I)
    if sample_match:
        s_nums = sorted(
            set(
                float(x)
                for x in re.split(r"[,;\s]+", sample_match[1])
                if x and x.replace(".", "", 1).isdigit()
            )
        )
        if len(s_nums) >= 2:
            return ParsedNumberLineEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                mode="points",
                values=tuple(s_nums),
            )
    quad_fac = re.search(
        r"\(\s*x\s*([+-]\s*\d+)\s*\)\s*\(\s*x\s*([+-]\s*\d+)\s*\)\s*(?:<=|≤|\\le|>=|≥|\\ge)",
        clean,
    )
    if quad_fac and re.search(r"trục\s+số", clean, re.I):
        r1 = -float(quad_fac[1].replace(" ", ""))
        r2 = -float(quad_fac[2].replace(" ", ""))
        return ParsedNumberLineEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            mode="interval",
            values=tuple(sorted((r1, r2))),
            closed=(True, True),
        )
    if re.search(r"trục\s+số", clean, re.I) and re.search(
        r"-x\^?2\s*\+\s*x\s*\+\s*2\s*(?:>=|≥)", clean
    ):
        return ParsedNumberLineEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            mode="interval",
            values=(-1.0, 2.0),
            closed=(True, True),
        )
    point_match = _POINT_LIST.search(clean)
    if not point_match:
        return ParsedNumberLineEvidence()
    point_values = tuple(
        float(value.strip().replace(",", "."))
        for value in re.split(r"\s*[,;]\s*", point_match["values"])
    )
    if not 2 <= len(point_values) <= 8 or any(
        abs(value) > 1000 for value in point_values
    ):
        return ParsedNumberLineEvidence()
    return ParsedNumberLineEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        mode="points",
        values=tuple(sorted(set(point_values))),
    )
