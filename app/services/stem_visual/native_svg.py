"""Normalize actual TikZ/dvisvgm paths into the accepted, verifiable SVG subset."""

import math
import re
from xml.etree import ElementTree as ET

from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    RightAngleMarkerElement,
    SegmentElement,
    VisualSpec,
)
from app.services.stem_visual.font_profile import embedded_font_css

SVG = "{http://www.w3.org/2000/svg}"


def add_arrow_marker(definitions: ET.Element) -> None:
    """Add the shared black vector arrowhead to SVG definitions."""
    marker = ET.SubElement(
        definitions,
        SVG + "marker",
        {
            "id": "vector-arrow",
            "viewBox": "0 0 10 10",
            "refX": "10",
            "refY": "5",
            "markerWidth": "8",
            "markerHeight": "8",
            "orient": "auto",
            "markerUnits": "userSpaceOnUse",
        },
    )
    ET.SubElement(
        marker,
        SVG + "path",
        {
            "d": "M 0 0 L 10 5 L 0 10 Z",
            "fill": "black",
        },
    )


def _first_point(path: str) -> tuple[float, float]:
    match = re.match(r"M\s*([-+]?(?:\d*\.\d+|\d+))\s*([-+]?(?:\d*\.\d+|\d+))C", path)
    if (
        not match
        or path.count("C") + path.count("S") < 2
        or not path.endswith("Z")
        or re.sub(r"[MCSZ]|[-+]?(?:\d*\.\d+|\d+)|[\s,]", "", path)
    ):
        raise ValueError("Malformed native point")
    return float(match[1]) - 4, float(match[2])


def _path_positions(path: str, dx: float, dy: float) -> list[tuple[float, float]]:
    if re.sub(r"[MLHVZ]|[-+]?(?:\d*\.\d+|\d+)|[\s,]", "", path):
        raise ValueError("Unsupported native path command")
    tokens = re.findall(r"[MLHVZ]|[-+]?(?:\d*\.\d+|\d+)", path)
    positions: list[tuple[float, float]] = []
    cursor = [0.0, 0.0]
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
        elif command == "Z":
            if not positions:
                raise ValueError("Closed path has no starting point")
            cursor = [positions[0][0] + dx, positions[0][1] + dy]
        else:
            raise ValueError("Malformed native path")
        positions.append((cursor[0] - dx, cursor[1] - dy))
    return positions


def _check_dash_style(path: ET.Element, expected_dashed: bool) -> None:
    """Confirm the compiler emitted a real dash pattern before normalizing it."""
    actual = path.get("stroke-dasharray")
    if not expected_dashed:
        if actual is not None:
            raise ValueError("Unexpected native dashed path")
        return
    if actual is None:
        raise ValueError("Native dashed path missing dash pattern")
    values = actual.replace(",", " ").split()
    try:
        lengths = [float(value) for value in values]
    except ValueError as error:
        raise ValueError("Malformed native dash pattern") from error
    if len(lengths) < 2 or any(
        not math.isfinite(value) or value <= 0 for value in lengths
    ):
        raise ValueError("Malformed native dash pattern")


def normalize_native_svg(document: ET.Element, spec: VisualSpec) -> ET.Element:
    """Read compiler-produced geometry; preserve its coordinates for G7–G9 checks."""
    groups = {
        node.get("id"): node
        for node in document.iter()
        if node.tag.endswith("g") and node.get("id")
    }
    points = {item.id: item for item in spec.elements if isinstance(item, PointElement)}
    visible_points = [item for item in points.values() if item.visible]
    if visible_points:
        anchor = visible_points[0]
        anchor_path = next(
            child for child in groups[anchor.id] if child.tag.endswith("path")
        )
        anchor_x, anchor_y = _first_point(anchor_path.get("d", ""))
        dx, dy = anchor_x - anchor.x, anchor_y - anchor.y
    else:
        anchor_segment = next(
            (item for item in spec.elements if isinstance(item, SegmentElement)), None
        )
        if anchor_segment is not None:
            anchor_path = next(
                child
                for child in groups[anchor_segment.id]
                if child.tag.endswith("path")
            )
            anchor_x, anchor_y = _path_positions(anchor_path.get("d", ""), 0.0, 0.0)[0]
            anchor = points[anchor_segment.from_point]
            dx, dy = anchor_x - anchor.x, anchor_y - anchor.y
        else:
            anchor_polyline = next(
                (item for item in spec.elements if isinstance(item, PolylineElement)),
                None,
            )
            if anchor_polyline is not None and anchor_polyline.id in groups:
                anchor_path = None
                for child in groups[anchor_polyline.id]:
                    if child.tag.endswith("path"):
                        anchor_path = child
                        break
                if anchor_path is not None:
                    anchor_x, anchor_y = _path_positions(
                        anchor_path.get("d", ""), 0.0, 0.0
                    )[0]
                    target_x, target_y = anchor_polyline.points[0]
                    dx, dy = anchor_x - target_x, anchor_y - target_y
                else:
                    dx, dy = 0.0, 0.0
            else:
                dx, dy = 0.0, 0.0
    root = ET.Element(
        SVG + "svg",
        {
            "viewBox": f"0 0 {spec.layout.width:g} {spec.layout.height:g}",
            "width": f"{spec.layout.width:g}",
            "height": f"{spec.layout.height:g}",
            "style": "background-color: #ffffff",
        },
    )
    definitions = ET.SubElement(root, SVG + "defs")
    ET.SubElement(definitions, SVG + "style", {"type": "text/css"}).text = (
        embedded_font_css()
    )
    if any(
        isinstance(item, SegmentElement) and item.arrow_end for item in spec.elements
    ):
        add_arrow_marker(definitions)
    for item in spec.elements:
        if (
            isinstance(item, LabelElement)
            or isinstance(item, PointElement)
            and not item.visible
        ):
            continue
        paths = [child for child in groups[item.id] if child.tag.endswith("path")]
        if len(paths) != (
            2 if isinstance(item, SegmentElement) and item.arrow_end else 1
        ):
            raise ValueError(f"Native primitive inventory mismatch: {item.id}")
        path = paths[0].get("d", "")
        if isinstance(item, (SegmentElement, PolylineElement)):
            _check_dash_style(paths[0], item.style == "dashed")
        if isinstance(item, PointElement):
            try:
                px, py = _first_point(path)
            except ValueError as error:
                raise ValueError(f"Malformed native point: {item.id}") from error
            ET.SubElement(
                root,
                SVG + "circle",
                {
                    "id": item.id,
                    "cx": f"{px - dx:.5f}",
                    "cy": f"{py - dy:.5f}",
                    "r": "4",
                    "fill": "black",
                },
            )
            continue
        positions = _path_positions(path, dx, dy)
        if isinstance(item, SegmentElement) and len(positions) == 2:
            first, last = positions
            if item.arrow_end:
                expected_start = points[item.from_point]
                expected_end = points[item.to_point]
                if (
                    abs(first[0] - expected_start.x) > 1
                    or abs(first[1] - expected_start.y) > 1
                    or abs(last[0] - expected_end.x) > 20
                    or abs(last[1] - expected_end.y) > 20
                ):
                    raise ValueError("Native arrow shaft differs from validated spec")
                arrow_path = paths[1].get("d", "")
                if not arrow_path.startswith("M") or "C" not in arrow_path:
                    raise ValueError("Native arrowhead missing")
                first = (expected_start.x, expected_start.y)
                last = (expected_end.x, expected_end.y)
            ET.SubElement(
                root,
                SVG + "line",
                {
                    "id": item.id,
                    "x1": f"{first[0]:.5f}",
                    "y1": f"{first[1]:.5f}",
                    "x2": f"{last[0]:.5f}",
                    "y2": f"{last[1]:.5f}",
                    "stroke": "black",
                    "stroke-width": "1.5",
                    "fill": "none",
                    **({"stroke-dasharray": "6,4"} if item.style == "dashed" else {}),
                    **({"marker-end": "url(#vector-arrow)"} if item.arrow_end else {}),
                },
            )
        elif isinstance(item, PolylineElement) and len(positions) == len(item.points):
            ET.SubElement(
                root,
                SVG + "polyline",
                {
                    "id": item.id,
                    "points": " ".join(f"{x:.5f},{y:.5f}" for x, y in positions),
                    "stroke": "black",
                    "stroke-width": "1.5",
                    "fill": "none",
                    **({"stroke-dasharray": "6,4"} if item.style == "dashed" else {}),
                },
            )
        elif isinstance(item, RightAngleMarkerElement) and len(positions) == 3:
            geometry = "M " + " L ".join(f"{x:.5f} {y:.5f}" for x, y in positions)
            ET.SubElement(
                root,
                SVG + "path",
                {
                    "id": item.id,
                    "d": geometry,
                    "stroke": "black",
                    "stroke-width": "1.5",
                    "fill": "none",
                },
            )
        else:
            raise ValueError("Wrong native path cardinality")
    for node in document.iter():
        if node.tag.endswith("text"):
            root.append(node)
    return root
