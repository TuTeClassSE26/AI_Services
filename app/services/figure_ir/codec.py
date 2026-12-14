"""Figure descriptions travel as ``figure_source`` text: a readable summary, then the JSON.

The Backend, the queue and the stored question keep ``figure_source`` as plain text, so a
description needs no new field anywhere: the summary is what a teacher (and the stem checks)
read, the JSON after ``MARKER`` is what the renderer draws.
"""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from app.services.figure_ir.models import (
    FigureIR,
    GraphFigure,
    OxyFigure,
    OxyzFigure,
    RoundFigure,
    SolidFigure,
)

MARKER = "⟦hình⟧"


def encode(ir: FigureIR) -> str:
    """``figure_source`` text for a description: summary, marker, compact JSON."""
    payload = ir.model_dump(mode="json", exclude_none=True, exclude_defaults=False)
    payload = {"kind": ir.kind, ir.kind: payload[ir.kind]}
    return f"{summary(ir)}\n{MARKER}{json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}"


def decode(text: str | None) -> FigureIR | None:
    """The description carried by a ``figure_source`` text, or None."""
    if not text or MARKER not in text:
        return None
    raw = text.split(MARKER, 1)[1].strip()
    try:
        return FigureIR.model_validate(json.loads(raw))
    except (ValueError, ValidationError):
        return None


def summary_of(text: str | None) -> str:
    """The readable part of a ``figure_source`` (the whole text when it carries no JSON)."""
    return (text or "").split(MARKER, 1)[0].strip()


def fmt(value: float) -> str:
    """A number the way the question writes it: 3, 2,5, -1."""
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text.replace(".", ",")


# --- Summaries ----------------------------------------------------------------------------

_SEGMENT_NAMES = {
    "cylinder": "hình trụ",
    "cone": "hình nón",
    "frustum": "hình nón cụt",
    "hemisphere": "nửa hình cầu",
    "sphere": "hình cầu",
    "ring": "vành trụ",
}


def _round_summary(figure: RoundFigure) -> str:
    unit = figure.unit
    parts: list[str] = []
    for index, body in enumerate(figure.bodies):
        pieces: list[str] = []
        for segment in body.segments:
            words = [_SEGMENT_NAMES[segment.kind]]
            if segment.kind == "ring":
                if segment.r:
                    words.append(f"bán kính ngoài {fmt(segment.r)} {unit}")
                if segment.r2:
                    words.append(f"bán kính trong {fmt(segment.r2)} {unit}")
            elif segment.kind == "frustum":
                if segment.r:
                    words.append(f"bán kính đáy trên {fmt(segment.r)} {unit}")
                if segment.r2:
                    words.append(f"bán kính đáy dưới {fmt(segment.r2)} {unit}")
            elif segment.r:
                words.append(f"bán kính {fmt(segment.r)} {unit}")
            if segment.h:
                words.append(f"cao {fmt(segment.h)} {unit}")
            if segment.l:
                words.append(f"đường sinh {fmt(segment.l)} {unit}")
            if segment.kind == "cone":
                words.append(
                    "đỉnh chúc xuống" if segment.apex == "down" else "đỉnh hướng lên"
                )
            pieces.append(", ".join(words))
        label = f"Vật {index + 1}" if len(figure.bodies) > 1 else "Vật"
        text = f"{label} (từ trên xuống): " + "; ".join(pieces) + "."
        for collar in body.collars:
            on = _SEGMENT_NAMES[
                body.segments[min(collar.on, len(body.segments) - 1)].kind
            ]
            words = [
                "Dải quấn quanh" if collar.kind == "band" else "Vành trụ ôm quanh",
                on,
            ]
            if collar.from_top is not None:
                words.append(f"cách mép trên {fmt(collar.from_top)} {unit}")
            elif collar.at_foot:
                words.append("sát chân")
            if collar.h:
                words.append(f"cao {fmt(collar.h)} {unit}")
            if collar.r_out:
                words.append(f"bán kính ngoài {fmt(collar.r_out)} {unit}")
            text += " " + ", ".join(words) + "."
        parts.append(text)
    if figure.arrangement == "inside":
        parts.append("Vật 2 đặt bên trong vật 1.")
    elif figure.arrow:
        parts.append("Mũi tên từ vật 1 sang vật 2.")
    return " ".join(parts)


_BASE_NAMES = {
    "triangle": "tam giác",
    "right_triangle": "tam giác vuông",
    "isosceles_triangle": "tam giác cân",
    "equilateral_triangle": "tam giác đều",
    "square": "hình vuông",
    "rectangle": "hình chữ nhật",
    "rhombus": "hình thoi",
    "parallelogram": "hình bình hành",
    "trapezoid": "hình thang",
}
_POINT_KINDS = {
    "midpoint": "là trung điểm của {of}",
    "on_segment": "thuộc đoạn {of}",
    "centroid": "là trọng tâm tam giác {of}",
    "center": "là tâm đáy",
    "foot": "là hình chiếu của {first} lên {rest}",
    "intersection": "là giao điểm của {pair}",
}


def _solid_summary(figure: SolidFigure) -> str:
    base = "".join(figure.base_vertices)
    top = "".join(figure.top_vertices)
    if figure.kind == "pyramid":
        head = f"Hình chóp {figure.apex or 'S'}.{base}, đáy {base} là {_BASE_NAMES[figure.base]}"
        if figure.apex_over == "vertex" and figure.apex_ref:
            head += f", {figure.apex or 'S'}{figure.apex_ref} vuông góc với đáy"
        elif figure.apex_over == "midpoint" and figure.apex_ref:
            head += f", chân đường cao là trung điểm của {figure.apex_ref}"
        elif figure.apex_over == "center":
            head += ", chân đường cao là tâm đáy"
    elif figure.kind == "tetrahedron":
        head = f"Tứ diện {base}{figure.apex or 'D'}"
    else:
        name = {
            "prism": "Hình lăng trụ" + ("" if figure.oblique else " đứng"),
            "box": "Hình hộp chữ nhật",
            "cube": "Hình lập phương",
        }[figure.kind]
        head = f"{name} {base}.{top}, đáy là {_BASE_NAMES[figure.base]}"
    if figure.right_at:
        head += f" (vuông tại {figure.right_at})"
    facts = [
        f"{length.edge} = {fmt(length.value)} {figure.unit}"
        for length in figure.lengths
    ]
    if figure.height:
        facts.append(f"chiều cao {fmt(figure.height)} {figure.unit}")
    text = head + (": " + ", ".join(facts) if facts else "") + "."
    for point in figure.points:
        of = "".join(point.of)
        phrase = _POINT_KINDS[point.kind].format(
            of=of,
            first=point.of[0] if point.of else "",
            rest="".join(point.of[1:]),
            pair=f"{''.join(point.of[:2])} và {''.join(point.of[2:])}",
        )
        if point.kind == "on_segment" and point.ratio:
            phrase += f" với tỉ số {fmt(point.ratio)}"
        text += f" {point.name} {phrase}."
    if figure.segments:
        text += " Nối " + ", ".join(figure.segments) + "."
    if figure.vectors:
        text += " Vẽ các vectơ " + ", ".join(figure.vectors) + "."
    for section in figure.sections:
        text += f" Thiết diện {''.join(section)}."
    return text


def _signed(value: float, name: str, first: bool) -> str:
    if abs(value) < 1e-12:
        return ""
    sign = "-" if value < 0 else ("" if first else "+")
    magnitude = abs(value)
    coefficient = "" if name and abs(magnitude - 1) < 1e-12 else fmt(magnitude)
    return f"{sign}{coefficient}{name}" if first else f" {sign} {coefficient}{name}"


def linear_text(coefficients: list[tuple[float, str]], constant: float) -> str:
    """``2x - y + 1`` for [(2, 'x'), (-1, 'y')] and 1."""
    out = ""
    for value, name in coefficients:
        out += _signed(value, name, not out)
    if abs(constant) > 1e-12 or not out:
        out += _signed(constant, "", not out) if out else fmt(constant)
    return out


def _point_list(points: list) -> str:
    return ", ".join(
        f"{p.name}({'; '.join(fmt(v) for v in (p.x, p.y, getattr(p, 'z', None)) if v is not None)})"
        for p in points
    )


def _oxy_summary(figure: OxyFigure) -> str:
    items: list[str] = []
    if figure.points:
        items.append(_point_list(figure.points))
    items += [f"vectơ {v}" for v in figure.vectors]
    items += [f"đoạn {s}" for s in figure.segments]
    items += [f"đa giác {p}" for p in figure.polygons]
    for line in figure.lines:
        items.append(
            f"đường thẳng {line.name}: {linear_text([(line.a, 'x'), (line.b, 'y')], line.c)} = 0"
        )
    for circle in figure.circles:
        center = circle.center_name or "I"
        items.append(
            f"đường tròn ({circle.name}) tâm {center}({fmt(circle.cx)}; {fmt(circle.cy)}), bán kính {fmt(circle.r)}"
        )
    for conic in figure.conics:
        if conic.kind == "parabola":
            items.append(f"parabol ({conic.name}): y^2 = {fmt(2 * (conic.p or 1))}x")
        else:
            sign = "+" if conic.kind == "ellipse" else "-"
            word = "elip" if conic.kind == "ellipse" else "hypebol"
            items.append(
                f"{word} ({conic.name}): x^2/{fmt((conic.a or 1) ** 2)} {sign} y^2/{fmt((conic.b or 1) ** 2)} = 1"
            )
    head = "Hệ trục Oxy" if figure.axes else "Hình vectơ"
    return f"{head}: " + "; ".join(items) + "."


def _oxyz_summary(figure: OxyzFigure) -> str:
    items: list[str] = []
    if figure.points:
        items.append(_point_list(figure.points))
    items += [f"vectơ {v}" for v in figure.vectors]
    items += [f"đoạn {s}" for s in figure.segments]
    items += [
        f"tam giác {p}" if len(p) == 3 else f"đa giác {p}" for p in figure.polygons
    ]
    for sphere in figure.spheres:
        items.append(
            f"mặt cầu ({sphere.name}) tâm {sphere.center_name}({fmt(sphere.cx)}; {fmt(sphere.cy)}; {fmt(sphere.cz)}), bán kính {fmt(sphere.r)}"
        )
    for plane in figure.planes:
        items.append(
            f"mặt phẳng ({plane.name}): {linear_text([(plane.a, 'x'), (plane.b, 'y'), (plane.c, 'z')], plane.d)} = 0"
        )
    for line in figure.lines:
        items.append(
            f"đường thẳng {line.name} qua ({fmt(line.x0)}; {fmt(line.y0)}; {fmt(line.z0)}), vectơ chỉ phương ({fmt(line.u)}; {fmt(line.v)}; {fmt(line.w)})"
        )
    return "Trong không gian Oxyz: " + "; ".join(items) + "."


def _graph_summary(figure: GraphFigure) -> str:
    items = [f"đồ thị ({f.name}): y = {f.expr}" for f in figure.functions]
    items += [f"đường thẳng x = {fmt(x)}" for x in figure.vertical_lines]
    if figure.points:
        items.append(_point_list(figure.points))
    if figure.shade:
        shade = figure.shade
        upper = figure.functions[min(shade.upper, len(figure.functions) - 1)].name
        lower = (
            f"({figure.functions[min(shade.lower, len(figure.functions) - 1)].name})"
            if shade.lower is not None
            else "trục hoành"
        )
        items.append(
            f"tô miền giới hạn bởi ({upper}), {lower}, x = {fmt(shade.from_x)}, x = {fmt(shade.to_x)}"
        )
    return "Hệ trục Oxy: " + "; ".join(items) + "."


def summary(ir: FigureIR) -> str:
    """A readable Vietnamese statement of the figure."""
    body = ir.body()
    if isinstance(body, RoundFigure):
        return _round_summary(body)
    if isinstance(body, SolidFigure):
        return _solid_summary(body)
    if isinstance(body, OxyFigure):
        return _oxy_summary(body)
    if isinstance(body, OxyzFigure):
        return _oxyz_summary(body)
    if isinstance(body, GraphFigure):
        return _graph_summary(body)
    return ""


def strip_marker(text: str) -> str:
    """Text without the JSON part (for checks that read the figure as words)."""
    return re.sub(rf"\s*{re.escape(MARKER)}.*$", "", text or "", flags=re.S)
