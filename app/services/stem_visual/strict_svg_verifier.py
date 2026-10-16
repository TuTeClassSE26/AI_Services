"""Closed SVG subset and exact primitive/label checks for the triangle template."""

import math
import re
from dataclasses import replace
from xml.etree import ElementTree as ET

from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    LabelElement,
    LineElement,
    PointElement,
    PolylineElement,
    ProblemData,
    RightAngleMarkerElement,
    SegmentElement,
    VisualRequirement,
    VisualSpec,
)
from app.services.stem_visual.font_profile import FONT_FAMILY, embedded_font_css
from app.services.stem_visual.verifier import DefaultVisualVerifier
from app.services.stem_visual_stages import RenderResult, VerificationStageResult


class StrictTriangleSvgVerifier(DefaultVisualVerifier):
    """Verify emitted bytes independently of renderer's claimed element inventory."""

    def verify_output(
        self,
        snapshot: FinalQuestionSnapshot,
        problem_data: ProblemData,
        requirement: VisualRequirement,
        spec: VisualSpec,
        render_result: RenderResult,
    ) -> tuple[VerificationStageResult, ...]:
        """Reject unsafe markup, missing/extra owners, wrong labels and geometry."""
        reports = super().verify_output(
            snapshot, problem_data, requirement, spec, render_result
        )
        failures = []
        try:
            raw = render_result.output_bytes
            if render_result.mime_type != "image/svg+xml" or len(raw) > 5 * 1024 * 1024:
                raise ValueError("SVG MIME/size invalid")
            if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
                raise ValueError("SVG entity declaration forbidden")
            root = ET.fromstring(raw)
            expected = {
                element.id: element
                for element in spec.elements
                if not isinstance(element, LabelElement)
                and not (isinstance(element, PointElement) and not element.visible)
            }
            labels = {
                "lbl_" + element.id: element.label
                for element in spec.elements
                if isinstance(element, (PointElement, SegmentElement, LineElement))
                and element.label
            }
            labels.update(
                {
                    element.id: element.text
                    for element in spec.elements
                    if isinstance(element, LabelElement)
                }
            )
            actual = {}
            arrow_expected = any(
                isinstance(e, SegmentElement) and e.arrow_end for e in spec.elements
            )
            marker_paths = set()
            allowed = {
                "svg": {"version", "width", "height", "viewBox", "style"},
                "g": {"id"},
                "line": {
                    "id",
                    "x1",
                    "y1",
                    "x2",
                    "y2",
                    "stroke",
                    "stroke-width",
                    "fill",
                    "stroke-dasharray",
                    "marker-end",
                },
                "polyline": {
                    "id",
                    "points",
                    "stroke",
                    "stroke-width",
                    "fill",
                    "stroke-dasharray",
                },
                "circle": {"id", "cx", "cy", "r", "fill"},
                "path": {"id", "d", "stroke", "stroke-width", "fill"},
                "text": {
                    "id",
                    "x",
                    "y",
                    "text-anchor",
                    "dominant-baseline",
                    "font-family",
                    "font-size",
                    "fill",
                },
            }
            for node in root.iter():
                tag = node.tag.rsplit("}", 1)[-1]
                if tag == "defs" and not node.attrib:
                    if len(node) != (2 if arrow_expected else 1) or not node[
                        0
                    ].tag.endswith("style"):
                        raise ValueError("Unknown SVG definitions")
                    if arrow_expected:
                        marker = node[1]
                        if (
                            not marker.tag.endswith("marker")
                            or marker.attrib
                            != {
                                "id": "vector-arrow",
                                "viewBox": "0 0 10 10",
                                "refX": "10",
                                "refY": "5",
                                "markerWidth": "8",
                                "markerHeight": "8",
                                "orient": "auto",
                                "markerUnits": "userSpaceOnUse",
                            }
                            or len(marker) != 1
                            or not marker[0].tag.endswith("path")
                            or marker[0].attrib
                            != {"d": "M 0 0 L 10 5 L 0 10 Z", "fill": "black"}
                        ):
                            raise ValueError("Unknown SVG arrow definition")
                        marker_paths.add(marker[0])
                    continue
                if tag == "marker" or node in marker_paths:
                    continue
                if tag == "style":
                    if (
                        node.attrib != {"type": "text/css"}
                        or node.text != embedded_font_css()
                    ):
                        raise ValueError("Unknown stylesheet/font resource")
                    continue
                if tag not in allowed or set(node.attrib) - allowed[tag]:
                    raise ValueError("Unknown SVG tag/attribute or transform")
                if tag == "svg" and node.get("style") not in (
                    None,
                    "background-color: #ffffff",
                ):
                    raise ValueError("Unexpected SVG background style")
                if tag not in ("svg", "g"):
                    identity = node.get("id")
                    if not identity or identity in actual:
                        raise ValueError("Missing/duplicate primitive ID")
                    actual[identity] = node
                if tag != "text" and (node.text or "").strip():
                    raise ValueError("Unexpected nonlabel text")
                for name in ("fill", "stroke"):
                    if node.get(name) not in (None, "none", "black"):
                        raise ValueError("Nonblack SVG presentation")
            if set(actual) != set(expected) | set(labels):
                raise ValueError("Missing/extra rendered primitive or label")
            for identity, text in labels.items():
                node = actual[identity]
                if not node.tag.endswith("text") or "".join(node.itertext()) != text:
                    raise ValueError(
                        "Rendered label differs from exact spec owner/text"
                    )
                if node.get("fill") != "black":
                    raise ValueError("Label must be visible black")
                if (
                    node.get("font-size") != "18"
                    or node.get("font-family") != FONT_FAMILY
                ):
                    raise ValueError("Label outside accepted style profile")
                for coordinate, limit in (
                    ("x", spec.layout.width),
                    ("y", spec.layout.height),
                ):
                    value = float(node.get(coordinate, "nan"))
                    if not math.isfinite(value) or not 5 <= value <= limit - 5:
                        raise ValueError("Label outside readable viewport")
            points = {e.id: e for e in spec.elements if isinstance(e, PointElement)}
            segments = {e.id: e for e in spec.elements if isinstance(e, SegmentElement)}

            def check(node, name, target):
                value = float(node.get(name, "nan"))
                if not math.isfinite(value) or abs(value - target) > 0.03:
                    raise ValueError("Rendered geometry differs from validated spec")

            for identity, element in expected.items():
                node = actual[identity]
                if isinstance(element, PointElement):
                    if not node.tag.endswith("circle") or node.get("fill") != "black":
                        raise ValueError("Wrong point primitive")
                    check(node, "cx", element.x)
                    check(node, "cy", element.y)
                    check(node, "r", 4)
                elif isinstance(element, SegmentElement):
                    if not node.tag.endswith("line") or node.get("stroke") != "black":
                        raise ValueError("Wrong segment primitive")
                    if node.get("stroke-width") != "1.5" or node.get("fill") != "none":
                        raise ValueError("Invisible or unexpected segment style")
                    if getattr(element, "style", "solid") == "dashed":
                        if node.get("stroke-dasharray") != "6,4":
                            raise ValueError(
                                "Dashed segment missing expected dasharray"
                            )
                    elif "stroke-dasharray" in node.attrib:
                        raise ValueError("Unexpected dashed style on solid segment")
                    if node.get("marker-end") != (
                        "url(#vector-arrow)" if element.arrow_end else None
                    ):
                        raise ValueError("Unexpected or missing arrow marker")
                    p1, p2 = points[element.from_point], points[element.to_point]
                    for name, target in (
                        ("x1", p1.x),
                        ("y1", p1.y),
                        ("x2", p2.x),
                        ("y2", p2.y),
                    ):
                        check(node, name, target)
                elif isinstance(element, PolylineElement):
                    if (
                        not node.tag.endswith("polyline")
                        or node.get("stroke") != "black"
                    ):
                        raise ValueError("Wrong polyline primitive")
                    if node.get("stroke-width") != "1.5" or node.get("fill") != "none":
                        raise ValueError("Wrong polyline style")
                    if (node.get("stroke-dasharray") == "6,4") != (
                        element.style == "dashed"
                    ):
                        raise ValueError("Wrong polyline dash style")
                    try:
                        positions = [
                            tuple(float(v) for v in pair.split(","))
                            for pair in node.get("points", "").split()
                        ]
                    except ValueError as error:
                        raise ValueError("Malformed polyline points") from error
                    if len(positions) != len(element.points) or any(
                        math.dist(actual_point, expected_point) > 0.03
                        for actual_point, expected_point in zip(
                            positions, element.points, strict=True
                        )
                    ):
                        raise ValueError(
                            "Rendered polyline differs from validated spec"
                        )
                elif isinstance(element, RightAngleMarkerElement):
                    if not node.tag.endswith("path") or node.get("stroke") != "black":
                        raise ValueError("Wrong right-angle primitive")
                    if node.get("stroke-width") != "1.5" or node.get("fill") != "none":
                        raise ValueError("Invisible or unexpected marker style")
                    path = node.get("d", "")
                    tokens = re.findall(r"[MLHV]|[-+]?(?:\d*\.\d+|\d+)", path)
                    if re.sub(r"[MLHV]|[-+]?(?:\d*\.\d+|\d+)|[\s,]", "", path):
                        raise ValueError("Unsupported marker path")
                    vertices, cursor = [], [0.0, 0.0]
                    index = 0
                    while index < len(tokens):
                        command = tokens[index]
                        index += 1
                        if command in ("M", "L"):
                            cursor = [float(tokens[index]), float(tokens[index + 1])]
                            index += 2
                        elif command == "H":
                            cursor[0] = float(tokens[index])
                            index += 1
                        elif command == "V":
                            cursor[1] = float(tokens[index])
                            index += 1
                        else:
                            raise ValueError("Malformed marker path")
                        vertices.append(tuple(cursor))
                    vertex = points[element.vertex]
                    offsets = []
                    for arm in (element.arm1, element.arm2):
                        segment = segments[arm]
                        end = points[
                            (
                                segment.from_point
                                if segment.to_point == element.vertex
                                else segment.to_point
                            )
                        ]
                        dx, dy = end.x - vertex.x, end.y - vertex.y
                        length = math.hypot(dx, dy)
                        offsets.append((20 * dx / length, 20 * dy / length))
                    u, v = offsets
                    wanted = [
                        (vertex.x + u[0], vertex.y + u[1]),
                        (vertex.x + u[0] + v[0], vertex.y + u[1] + v[1]),
                        (vertex.x + v[0], vertex.y + v[1]),
                    ]
                    if len(vertices) != 3 or any(
                        math.dist(a, b) > 0.05
                        for a, b in zip(vertices, wanted, strict=True)
                    ):
                        raise ValueError("Wrong right-angle marker geometry")
            view = [float(v) for v in root.get("viewBox", "").split()]
            if view != [0, 0, spec.layout.width, spec.layout.height]:
                raise ValueError("Wrong SVG viewport")
        except (
            ValueError,
            ET.ParseError,
            KeyError,
            IndexError,
            ZeroDivisionError,
        ) as error:
            failures.append(str(error))
        if failures:
            return tuple(
                replace(
                    report,
                    passed=False,
                    findings=report.findings + tuple(failures),
                    error_code="VISUAL_VERIFICATION_FAILED",
                )
                for report in reports
            )
        return reports
