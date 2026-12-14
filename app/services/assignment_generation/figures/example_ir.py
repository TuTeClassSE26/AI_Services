"""Figure descriptions of the hard examples of the families drawn from a description.

The prompt shows the model the description of its starting example, so a hard figure is
described with the same auxiliary points, objects and sections the example has. The
contract tests draw each description, check it invents no number of its sentence, and
check it reaches the level its slot asks for.
"""

from __future__ import annotations

import json

from app.services.assignment_generation.figures.catalog import (
    _COORDINATE_HARD_EXAMPLE,
    _PRISM_HARD_EXAMPLE,
    _SOLID_HARD_EXAMPLE,
    _SPACE_HARD_EXAMPLE,
    _SPHERE_PLANE_HARD_EXAMPLE,
)
from app.services.figure_ir.models import FigureIR

EXAMPLE_IR: dict[str, FigureIR] = {
    _SOLID_HARD_EXAMPLE: FigureIR.model_validate(
        {
            "kind": "solid",
            "solid": {
                "kind": "pyramid",
                "base": "square",
                "base_vertices": ["A", "B", "C", "D"],
                "apex": "S",
                "apex_over": "vertex",
                "apex_ref": "A",
                "lengths": [{"edge": "AB", "value": 4}, {"edge": "SA", "value": 3}],
                "points": [
                    {"name": "O", "kind": "center", "of": []},
                    {"name": "M", "kind": "midpoint", "of": ["S", "C"]},
                    {"name": "H", "kind": "foot", "of": ["A", "S", "B"]},
                ],
                "segments": ["AC", "BD", "OM", "AH"],
            },
        }
    ),
    _PRISM_HARD_EXAMPLE: FigureIR.model_validate(
        {
            "kind": "solid",
            "solid": {
                "kind": "prism",
                "base": "right_triangle",
                "base_vertices": ["A", "B", "C"],
                "top_vertices": ["A'", "B'", "C'"],
                "right_at": "A",
                "lengths": [
                    {"edge": "AB", "value": 3},
                    {"edge": "AC", "value": 4},
                    {"edge": "AA'", "value": 6},
                ],
                "points": [
                    {"name": "M", "kind": "midpoint", "of": ["B", "C"]},
                    {"name": "G", "kind": "centroid", "of": ["A'", "B'", "C'"]},
                    {"name": "H", "kind": "foot", "of": ["A", "A'", "M"]},
                ],
                "segments": ["AM", "A'M", "AH"],
            },
        }
    ),
    _COORDINATE_HARD_EXAMPLE: FigureIR.model_validate(
        {
            "kind": "oxy",
            "oxy": {
                "points": [
                    {"name": "A", "x": 1, "y": 4},
                    {"name": "B", "x": -3, "y": -2},
                    {"name": "C", "x": 5, "y": 0},
                ],
                "polygons": ["ABC"],
                "lines": [{"name": "d", "a": 1, "b": 2, "c": -3}],
                "circles": [
                    {"name": "C", "cx": 1, "cy": 1, "r": 2, "center_name": "I"}
                ],
            },
        }
    ),
    _SPACE_HARD_EXAMPLE: FigureIR.model_validate(
        {
            "kind": "oxyz",
            "oxyz": {
                "points": [
                    {"name": "A", "x": 1, "y": 0, "z": 2},
                    {"name": "B", "x": 0, "y": 3, "z": 1},
                    {"name": "C", "x": 2, "y": 1, "z": 0},
                    {"name": "D", "x": 3, "y": 2, "z": 4},
                ],
                "polygons": ["ABC"],
                "planes": [{"name": "P", "a": 1, "b": 1, "c": 1, "d": -6}],
            },
        }
    ),
    _SPHERE_PLANE_HARD_EXAMPLE: FigureIR.model_validate(
        {
            "kind": "oxyz",
            "oxyz": {
                "points": [
                    {"name": "M", "x": 0, "y": 1, "z": 4},
                    {"name": "A", "x": 3, "y": 0, "z": 1},
                ],
                "spheres": [
                    {"name": "S", "cx": 1, "cy": 2, "cz": 2, "r": 3, "center_name": "I"}
                ],
                "planes": [{"name": "P", "a": 2, "b": 1, "c": -2, "d": 9}],
                "lines": [
                    {"name": "d", "x0": 3, "y0": 0, "z0": 1, "u": 1, "v": -1, "w": 2}
                ],
            },
        }
    ),
}


def example_ir_text(example: str) -> str:
    """Prompt line showing the description of ``example`` ("" when it has none).

    Args:
        example: The example a slot starts from.

    Returns:
        One Vietnamese line with the compact JSON body, ending with a newline, or "".
    """
    ir = EXAMPLE_IR.get(example)
    if ir is None:
        return ""
    body = ir.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
    return (
        "Mô tả figure_ir của hình mẫu (tham khảo cách khai báo điểm phụ, đoạn nối; đổi số liệu "
        f"và cấu hình): {json.dumps(body[ir.kind], ensure_ascii=False, separators=(',', ':'))}\n"
    )
