"""A bounded, explicit interval or finite set of points on a number line."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .extended_graph import (
    _normalize,
    evaluate_graph_expression,
    parse_graph_expression,
)
from .right_triangle import TemplateMatchStatus

_NUMBER = r"[+-]?\d+(?:[.,]\d+)?"
_INTERVAL = re.compile(
    rf"(?P<left>[\[(])\s*(?P<a>{_NUMBER})\s*[;,]\s*(?P<b>{_NUMBER})\s*(?P<right>[\])])"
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


def parse_number_line_evidence(stem: str) -> ParsedNumberLineEvidence:
    """Accept one explicit bounded interval or a short list of given points."""
    if not re.search(
        r"trục\s+số|biểu\s+diễn\s+(?:khoảng|tập\s+hợp)|dãy\s+số|u_?\{?n\}?", stem, re.I
    ):
        return ParsedNumberLineEvidence()
    clean = stem.replace("$", "").replace(r"\left", "").replace(r"\right", "")
    sequence = _SEQUENCE.search(clean)
    if sequence:
        raw = re.split(r"\s+(?:với|khi|trong)\b", sequence[1], maxsplit=1, flags=re.I)[
            0
        ]
        raw = raw.strip().replace("n", "x")
        expression = _normalize(raw)
        try:
            parse_graph_expression(expression)
            graph_mode = bool(
                re.search(r"M_?\{?n\}?\s*\(\s*n\s*[;,]\s*u_?\{?n\}?", clean, re.I)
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
    if len(intervals) in (1, 2):
        if len(intervals) == 2:
            interval_values = tuple(
                float(match[key].replace(",", "."))
                for match in intervals
                for key in ("a", "b")
            )
            if all(
                -1000 <= interval_values[i] < interval_values[i + 1] <= 1000
                for i in (0, 2)
            ):
                return ParsedNumberLineEvidence(
                    match_status=TemplateMatchStatus.SUPPORTED,
                    mode="intervals",
                    values=interval_values,
                    closed=tuple(
                        match[side] == bracket
                        for match in intervals
                        for side, bracket in (("left", "["), ("right", "]"))
                    ),
                )
            return ParsedNumberLineEvidence()
        interval_match = intervals[0]
        a, b = (float(interval_match[key].replace(",", ".")) for key in ("a", "b"))
        if -1000 <= a < b <= 1000:
            return ParsedNumberLineEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                mode="interval",
                values=(a, b),
                closed=(interval_match["left"] == "[", interval_match["right"] == "]"),
            )
    if intervals:
        return ParsedNumberLineEvidence()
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
