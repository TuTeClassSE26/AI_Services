"""Checks a figure description must pass before it is drawn.

``problems`` finds descriptions that cannot be drawn as stated (a point used before it is
named, a ring wider inside than outside, a shaded strip outside the graph); ``invented``
finds numbers the description has but the question does not. Both return Vietnamese
sentences, sent back to the AI so it can correct the description.
"""

from __future__ import annotations

import math
import re

from app.services.figure_ir.graph_math import compile_expression
from app.services.figure_ir.models import (
    FigureIR,
    GraphFigure,
    OxyFigure,
    OxyzFigure,
    RoundFigure,
    SolidFigure,
)

_NUMBER = re.compile(r"(?<![\w.,])-?\d+(?:[.,]\d+)?(?![\d])")
_POINT_PAIR = re.compile(r"^([A-Z]'?\d?)([A-Z]'?\d?)$")


def split_points(text: str) -> list[str]:
    """``AB`` → [A, B]; ``AA'`` → [A, A']; ``ABCD`` → [A, B, C, D]."""
    return re.findall(r"[A-Z]'?\d?", text or "")


def _round_problems(figure: RoundFigure) -> list[str]:
    found: list[str] = []
    if figure.arrangement != "single" and len(figure.bodies) != 2:
        found.append("Cách đặt side_by_side/inside cần đúng 2 vật trong bodies.")
    if figure.arrangement == "single" and len(figure.bodies) != 1:
        found.append("Một vật (single) thì bodies chỉ có 1 phần tử.")
    for index, body in enumerate(figure.bodies):
        name = f"Vật {index + 1}"
        for position, segment in enumerate(body.segments):
            if (
                segment.kind == "ring"
                and segment.r
                and segment.r2
                and segment.r2 >= segment.r
            ):
                found.append(
                    f"{name}: vành có bán kính trong phải nhỏ hơn bán kính ngoài."
                )
            if segment.kind == "sphere" and len(body.segments) > 1:
                found.append(
                    f"{name}: hình cầu nguyên không xếp chồng với khối khác; dùng nửa hình cầu."
                )
            if segment.kind == "cone" and 0 < position < len(body.segments) - 1:
                found.append(
                    f"{name}: hình nón chỉ đứng ở đầu trên hoặc đầu dưới của chồng khối."
                )
            if (
                segment.kind == "cone"
                and segment.r
                and segment.h
                and segment.l
                and not math.isclose(
                    segment.l, math.hypot(segment.r, segment.h), rel_tol=0.02
                )
            ):
                found.append(f"{name}: đường sinh nón phải bằng căn(r^2 + h^2).")
        for collar in body.collars:
            if collar.on >= len(body.segments):
                found.append(
                    f"{name}: dải/vành quấn quanh khối số {collar.on} không có."
                )
                continue
            segment = body.segments[collar.on]
            if segment.kind not in ("cylinder", "frustum"):
                found.append(
                    f"{name}: dải/vành chỉ quấn quanh thân hình trụ (hoặc nón cụt)."
                )
            if (
                segment.h
                and collar.h
                and (collar.from_top or 0) + collar.h > segment.h + 1e-9
            ):
                found.append(
                    f"{name}: dải/vành vượt quá chiều cao của khối nó quấn quanh."
                )
            if (
                collar.kind == "ring"
                and collar.r_out
                and segment.r
                and collar.r_out <= segment.r
            ):
                found.append(
                    f"{name}: vành ôm quanh thân phải có bán kính ngoài lớn hơn bán kính thân."
                )
    return found


def _solid_problems(figure: SolidFigure) -> list[str]:
    found: list[str] = []
    quad = figure.base in (
        "square",
        "rectangle",
        "rhombus",
        "parallelogram",
        "trapezoid",
    )
    if len(figure.base_vertices) != (4 if quad else 3):
        found.append(
            f"Đáy {figure.base} cần {4 if quad else 3} đỉnh trong base_vertices."
        )
    if figure.kind in ("pyramid", "tetrahedron") and not figure.apex:
        found.append("Hình chóp/tứ diện cần apex.")
    if figure.kind in ("prism", "box", "cube") and len(figure.top_vertices) != len(
        figure.base_vertices
    ):
        found.append("Lăng trụ/hộp cần top_vertices cùng số đỉnh với đáy.")
    if figure.kind == "tetrahedron" and quad:
        found.append("Tứ diện có đáy tam giác.")
    named = (
        set(figure.base_vertices)
        | set(figure.top_vertices)
        | ({figure.apex} if figure.apex else set())
    )
    if len(named) != len(figure.base_vertices) + len(figure.top_vertices) + (
        1 if figure.apex else 0
    ):
        found.append("Các đỉnh phải có tên khác nhau.")
    if figure.foot:
        named.add(figure.foot)
    if (
        figure.apex_over == "vertex"
        and (figure.apex_ref or "") not in figure.base_vertices
    ):
        found.append(
            "apex_over=vertex cần apex_ref là một đỉnh đáy (ví dụ A khi SA vuông góc đáy)."
        )
    if figure.apex_over == "midpoint" and not (
        len(split_points(figure.apex_ref or "")) == 2
        and set(split_points(figure.apex_ref or "")) <= set(figure.base_vertices)
    ):
        found.append("apex_over=midpoint cần apex_ref là một cạnh đáy (ví dụ AB).")
    if figure.right_at and figure.right_at not in figure.base_vertices:
        found.append("right_at phải là một đỉnh đáy.")
    for length in figure.lengths:
        if not set(split_points(length.edge)) <= named:
            found.append(f"Độ dài {length.edge} dùng đỉnh chưa có.")
    needs = {
        "midpoint": 2,
        "on_segment": 2,
        "centroid": 3,
        "center": 0,
        "foot": (3, 4),
        "intersection": 4,
    }
    for point in figure.points:
        need = needs[point.kind]
        count = len(point.of)
        if (count not in need) if isinstance(need, tuple) else count != need:
            found.append(f"Điểm {point.name} ({point.kind}) cần đúng số điểm trong of.")
        missing = [name for name in point.of if name not in named]
        if missing:
            found.append(f"Điểm {point.name} dùng điểm chưa có: {', '.join(missing)}.")
        if point.name in named:
            found.append(f"Tên điểm {point.name} bị trùng.")
        if (
            point.kind == "center"
            and not quad
            and figure.base not in ("equilateral_triangle",)
        ):
            pass  # the circumcenter of a triangle base is fine
        named.add(point.name)
    for group, label in ((figure.segments, "Đoạn"), (figure.vectors, "Vectơ")):
        for segment in group:
            ends = split_points(segment)
            if len(ends) != 2 or not set(ends) <= named:
                found.append(f"{label} {segment} dùng điểm chưa có.")
    for section in figure.sections:
        if len(section) < 3 or not set(section) <= named:
            found.append(f"Thiết diện {''.join(section)} cần ít nhất 3 điểm đã có.")
    return found


def _coordinate_problems(figure: OxyFigure | OxyzFigure) -> list[str]:
    found: list[str] = []
    names = [point.name for point in figure.points]
    if len(set(names)) != len(names):
        found.append("Các điểm phải có tên khác nhau.")
    named = set(names)
    # Centers of circles and spheres are named points too.
    centers = getattr(figure, "circles", ()) or getattr(figure, "spheres", ())
    named |= {c.center_name for c in centers if getattr(c, "center_name", None)}
    for group, label in ((figure.segments, "Đoạn"), (figure.vectors, "Vectơ")):
        for item in group:
            ends = split_points(item)
            if len(ends) != 2 or not set(ends) <= named:
                found.append(f"{label} {item} cần hai điểm đã cho tọa độ.")
            elif ends[0] == ends[1]:
                found.append(f"{label} {item} có hai đầu trùng nhau.")
    for polygon in figure.polygons:
        if len(split_points(polygon)) < 3 or not set(split_points(polygon)) <= named:
            found.append(f"Đa giác {polygon} cần ít nhất 3 điểm đã cho tọa độ.")
    if isinstance(figure, OxyFigure):
        for line in figure.lines:
            if abs(line.a) < 1e-12 and abs(line.b) < 1e-12:
                found.append(f"Đường thẳng {line.name} có a = b = 0.")
        for conic in figure.conics:
            if conic.kind == "parabola" and not conic.p:
                found.append("Parabol cần p (y^2 = 2px).")
            if conic.kind != "parabola" and not (conic.a and conic.b):
                found.append(f"{conic.kind} cần a và b.")
    else:
        for plane in figure.planes:
            if max(abs(plane.a), abs(plane.b), abs(plane.c)) < 1e-12:
                found.append(f"Mặt phẳng ({plane.name}) có vectơ pháp tuyến bằng 0.")
        for space_line in figure.lines:
            if max(abs(space_line.u), abs(space_line.v), abs(space_line.w)) < 1e-12:
                found.append(
                    f"Đường thẳng {space_line.name} có vectơ chỉ phương bằng 0."
                )
    if not (
        figure.points
        or getattr(figure, "lines", None)
        or getattr(figure, "circles", None)
        or getattr(figure, "conics", None)
        or getattr(figure, "spheres", None)
        or getattr(figure, "planes", None)
    ):
        found.append("Hình chưa có đối tượng nào để vẽ.")
    return found


def _graph_problems(figure: GraphFigure) -> list[str]:
    found: list[str] = []
    for function in figure.functions:
        if compile_expression(function.expr) is None:
            found.append(
                f"Biểu thức '{function.expr}' không đọc được; chỉ dùng x, số, + - * / ^, "
                "sin, cos, tan, sqrt, ln, log, e^x, |x|."
            )
    shade = figure.shade
    if shade is not None:
        if shade.to_x <= shade.from_x:
            found.append("Miền tô cần from_x < to_x.")
        if shade.upper >= len(figure.functions) or (
            shade.lower is not None and shade.lower >= len(figure.functions)
        ):
            found.append("Miền tô dùng đồ thị không có.")
        elif not found:
            upper = compile_expression(figure.functions[shade.upper].expr)
            for x in (shade.from_x, shade.to_x, (shade.from_x + shade.to_x) / 2):
                if upper is None or upper(x) is None:
                    found.append(f"Đồ thị không xác định tại x = {x:g} trong miền tô.")
                    break
    if (
        figure.x_min is not None
        and figure.x_max is not None
        and figure.x_max <= figure.x_min
    ):
        found.append("x_min phải nhỏ hơn x_max.")
    return found


def problems(ir: FigureIR) -> list[str]:
    """Why the description cannot be drawn as stated (empty when it can)."""
    body = ir.body()
    if body is None:
        return [f"Thiếu mô tả hình trong trường {ir.kind}."]
    if isinstance(body, RoundFigure):
        return _round_problems(body)
    if isinstance(body, SolidFigure):
        return _solid_problems(body)
    if isinstance(body, (OxyFigure, OxyzFigure)):
        return _coordinate_problems(body)
    return _graph_problems(body)


# --- Numbers --------------------------------------------------------------------------------


def _round_numbers(figure: RoundFigure) -> list[float]:
    values: list[float] = []
    for body in figure.bodies:
        for segment in body.segments:
            values += [
                v
                for v in (segment.r, segment.r2, segment.h, segment.l)
                if v is not None
            ]
        for collar in body.collars:
            values += [
                v for v in (collar.from_top, collar.h, collar.r_out) if v is not None
            ]
    return values


def _figure_numbers(ir: FigureIR) -> list[float]:
    body = ir.body()
    if isinstance(body, RoundFigure):
        return _round_numbers(body)
    if isinstance(body, SolidFigure):
        return [length.value for length in body.lengths] + (
            [body.height] if body.height else []
        )
    if isinstance(body, OxyFigure):
        values = [v for p in body.points for v in (p.x, p.y)]
        values += [v for c in body.circles for v in (c.cx, c.cy)]
        return values
    if isinstance(body, OxyzFigure):
        values = [v for p in body.points for v in (p.x, p.y, p.z)]
        values += [v for s in body.spheres for v in (s.cx, s.cy, s.cz)]
        return values
    if isinstance(body, GraphFigure):
        values = list(body.vertical_lines)
        if body.shade:
            values += [body.shade.from_x, body.shade.to_x]
        return values
    return []


def text_numbers(text: str) -> set[float]:
    """Every number written in a text (3, 2,5, -1, 3.5), as floats."""
    plain = re.sub(
        r"[A-Z]\d",
        "",
        (text or "").replace("$", " ").replace("{", " ").replace("}", " "),
    )
    plain = re.sub(
        r"\\frac\s*(\d+)\s*(\d+)", lambda m: f"{int(m[1]) / int(m[2])}", plain
    )
    found: set[float] = set()
    for match in _NUMBER.finditer(plain):
        try:
            value = float(match.group(0).replace(",", "."))
        except ValueError:
            continue
        found.update({value, abs(value)})
    return found


def invented(ir: FigureIR, text: str) -> list[str]:
    """Numbers of the description that the question text never writes.

    Zero, one and halves of written numbers are allowed (a center at the origin, a radius
    read from a diameter). Line, plane and conic coefficients are not checked: the question
    writes them inside equations in many forms.
    """
    written = text_numbers(text) | {0.0, 1.0}
    written |= {v / 2 for v in list(written)} | {v * 2 for v in list(written)}
    written |= {math.sqrt(v) for v in list(written) if v > 0}
    extra = sorted(
        {
            v
            for v in _figure_numbers(ir)
            if not any(
                math.isclose(abs(v), w, rel_tol=1e-6, abs_tol=1e-9) for w in written
            )
        }
    )
    return [f"{v:g}" for v in extra]
