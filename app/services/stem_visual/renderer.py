"""Trusted SVG Renderer for Math V1A STEM Visuals (G6).

Produces safe, deterministic, standalone SVG images with Vietnamese font support,
bounded layout coordinates, explicit element markers, and rendered manifest.
"""

from __future__ import annotations

import html
import math
import re
from typing import Final

from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    RightAngleMarkerElement,
    SegmentElement,
    VisualSpec,
)
from app.services.stem_visual_stages import RenderResult, VisualRendererProtocol

# Standard typography and styling tokens
SVG_FONT_FAMILY: Final[str] = (
    "'Be Vietnam Pro', 'DejaVu Sans', 'Segoe UI', Arial, sans-serif"
)
SVG_POINT_COLOR: Final[str] = "#1e293b"  # Slate-800
SVG_SEGMENT_COLOR: Final[str] = "#334155"  # Slate-700
SVG_MARKER_COLOR: Final[str] = "#475569"  # Slate-600
SVG_TEXT_COLOR: Final[str] = "#0f172a"  # Slate-900
SVG_HIGHLIGHT_TEXT_COLOR: Final[str] = "#0369a1"  # Sky-700


def _sanitize_svg_text(text: str) -> str:
    """Escape text safely and remove any script/executable tags."""
    # First remove any embedded script or tag attempts
    cleaned = re.sub(r"<[^>]+>", "", text)
    # Then escape xml/html characters
    return html.escape(cleaned, quote=True)


class TrustedSvgRenderer(VisualRendererProtocol):
    """Deterministic, sandboxed SVG renderer for 2D geometry (G6)."""

    def render(self, spec: VisualSpec) -> RenderResult:
        """Render VisualSpec into safe SVG bytes and return element manifest."""
        layout = spec.layout
        width = layout.width
        height = layout.height

        rendered_elements: list[str] = []
        svg_parts: list[str] = []

        # SVG Root with viewBox and xml namespaces
        svg_parts.append(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}" style="background-color: #ffffff; font-family: {SVG_FONT_FAMILY};">'
        )
        svg_parts.append(
            "<defs>"
            "<style>"
            f".geom-point {{ fill: {SVG_POINT_COLOR}; }} "
            f".geom-segment {{ stroke: {SVG_SEGMENT_COLOR}; stroke-width: 2.5; stroke-linecap: round; }} "
            f".geom-marker {{ stroke: {SVG_MARKER_COLOR}; stroke-width: 1.8; fill: none; }} "
            f".geom-label {{ font-size: 16px; font-weight: 500; fill: {SVG_TEXT_COLOR}; user-select: none; }} "
            f".geom-point-label {{ font-size: 18px; font-weight: 600; fill: {SVG_TEXT_COLOR}; }} "
            f".geom-unknown-label {{ font-size: 17px; font-weight: 600; fill: {SVG_HIGHLIGHT_TEXT_COLOR}; }} "
            "</style>"
        )
        if any(
            isinstance(elem, SegmentElement) and elem.arrow_end
            for elem in spec.elements
        ):
            svg_parts.append(
                '<marker id="vector-arrow" viewBox="0 0 10 10" refX="14" refY="5" '
                'markerWidth="10" markerHeight="10" orient="auto" markerUnits="userSpaceOnUse">'
                '<path d="M 0 0 L 10 5 L 0 10 Z" fill="black" /></marker>'
            )
        svg_parts.append("</defs>")

        # Index points for geometry rendering
        points_map: dict[str, PointElement] = {
            elem.id: elem for elem in spec.elements if isinstance(elem, PointElement)
        }
        segments_map: dict[str, SegmentElement] = {
            elem.id: elem for elem in spec.elements if isinstance(elem, SegmentElement)
        }

        # 1. Render Segments
        for elem in spec.elements:
            if isinstance(elem, PolylineElement):
                coordinates = " ".join(f"{x:.2f},{y:.2f}" for x, y in elem.points)
                dash_attr = ' stroke-dasharray="6,4"' if elem.style == "dashed" else ""
                svg_parts.append(
                    f'<polyline id="{_sanitize_svg_text(elem.id)}" class="geom-segment" '
                    f'points="{coordinates}" fill="none"{dash_attr} />'
                )
                rendered_elements.append(elem.id)
            if isinstance(elem, SegmentElement):
                p1 = points_map.get(elem.from_point)
                p2 = points_map.get(elem.to_point)
                if p1 and p2:
                    dash_attr = (
                        ' stroke-dasharray="6,4"'
                        if getattr(elem, "style", "solid") == "dashed"
                        else ""
                    )
                    marker_attr = (
                        ' marker-end="url(#vector-arrow)"' if elem.arrow_end else ""
                    )
                    svg_parts.append(
                        f'<line id="{_sanitize_svg_text(elem.id)}" class="geom-segment" '
                        f'x1="{p1.x:.2f}" y1="{p1.y:.2f}" x2="{p2.x:.2f}" y2="{p2.y:.2f}"{dash_attr}'
                        f"{marker_attr} />"
                    )
                    rendered_elements.append(elem.id)

                    # Render Segment Label if present
                    if elem.label and elem.label.strip():
                        mid_x = (p1.x + p2.x) / 2.0
                        mid_y = (p1.y + p2.y) / 2.0
                        dx = p2.x - p1.x
                        dy = p2.y - p1.y
                        length = math.hypot(dx, dy)

                        # Normal vector for label offset
                        if length > 1e-4:
                            nx = -dy / length
                            ny = dx / length
                        else:
                            nx, ny = 0.0, -1.0

                        # Triangle side labels belong outside the triangle. The
                        # segment endpoint order alone does not determine that side.
                        if len(points_map) == 3 and len(segments_map) == 3:
                            opposite = next(
                                (
                                    point
                                    for point_id, point in points_map.items()
                                    if point_id not in (elem.from_point, elem.to_point)
                                ),
                                None,
                            )
                            if (
                                opposite
                                and (
                                    nx * (opposite.x - mid_x)
                                    + ny * (opposite.y - mid_y)
                                )
                                > 0
                            ):
                                nx, ny = -nx, -ny

                        # Determine if this is an unknown placeholder label
                        is_unknown = "?" in elem.label
                        offset_dist = 22.0
                        lbl_x = mid_x + nx * offset_dist
                        lbl_y = mid_y + ny * offset_dist

                        # Adjust vertical text centering baseline
                        css_class = "geom-unknown-label" if is_unknown else "geom-label"
                        safe_label = _sanitize_svg_text(elem.label)
                        svg_parts.append(
                            f'<text id="lbl_{_sanitize_svg_text(elem.id)}" class="{css_class}" '
                            f'x="{lbl_x:.2f}" y="{lbl_y:.2f}" text-anchor="middle" dominant-baseline="middle">'
                            f"{safe_label}"
                            f"</text>"
                        )
                        rendered_elements.append(f"lbl_{elem.id}")

        # 2. Render Right Angle Markers
        for elem in spec.elements:
            if isinstance(elem, RightAngleMarkerElement):
                vertex_pt = points_map.get(elem.vertex)
                arm1_seg = segments_map.get(elem.arm1)
                arm2_seg = segments_map.get(elem.arm2)

                if vertex_pt and arm1_seg and arm2_seg:
                    p1_id = (
                        arm1_seg.from_point
                        if arm1_seg.to_point == elem.vertex
                        else arm1_seg.to_point
                    )
                    p2_id = (
                        arm2_seg.from_point
                        if arm2_seg.to_point == elem.vertex
                        else arm2_seg.to_point
                    )
                    p1 = points_map.get(p1_id)
                    p2 = points_map.get(p2_id)

                    if p1 and p2:
                        v1 = (p1.x - vertex_pt.x, p1.y - vertex_pt.y)
                        v2 = (p2.x - vertex_pt.x, p2.y - vertex_pt.y)
                        mag1 = math.hypot(v1[0], v1[1])
                        mag2 = math.hypot(v2[0], v2[1])

                        if mag1 > 1e-4 and mag2 > 1e-4:
                            marker_size = 20.0
                            u1 = (
                                v1[0] / mag1 * marker_size,
                                v1[1] / mag1 * marker_size,
                            )
                            u2 = (
                                v2[0] / mag2 * marker_size,
                                v2[1] / mag2 * marker_size,
                            )

                            m1_x = vertex_pt.x + u1[0]
                            m1_y = vertex_pt.y + u1[1]
                            corner_x = vertex_pt.x + u1[0] + u2[0]
                            corner_y = vertex_pt.y + u1[1] + u2[1]
                            m2_x = vertex_pt.x + u2[0]
                            m2_y = vertex_pt.y + u2[1]

                            path_data = (
                                f"M {m1_x:.2f} {m1_y:.2f} "
                                f"L {corner_x:.2f} {corner_y:.2f} "
                                f"L {m2_x:.2f} {m2_y:.2f}"
                            )
                            svg_parts.append(
                                f'<path id="{_sanitize_svg_text(elem.id)}" class="geom-marker" d="{path_data}" />'
                            )
                            rendered_elements.append(elem.id)

        # 3. Render Points and Point Labels
        for elem in spec.elements:
            if isinstance(elem, PointElement):
                # Small circle for the point node
                if elem.visible:
                    svg_parts.append(
                        f'<circle id="{_sanitize_svg_text(elem.id)}" class="geom-point" '
                        f'cx="{elem.x:.2f}" cy="{elem.y:.2f}" r="4.0" />'
                    )
                    rendered_elements.append(elem.id)

                # Point display label
                if elem.label:
                    if elem.visible:
                        # Directional offset: place text slightly outside point
                        offset_x = 12.0
                        offset_y = 12.0
                        if elem.y < height / 2.0:
                            offset_y = -12.0  # Above
                        if elem.x < width / 2.0:
                            offset_x = -14.0  # Left
                        outgoing_vector = next(
                            (
                                points_map.get(segment.to_point)
                                for segment in segments_map.values()
                                if segment.arrow_end and segment.from_point == elem.id
                            ),
                            None,
                        )
                        if outgoing_vector is not None:
                            # Keep the start label off the arrow shaft.
                            offset_x = -14.0 if outgoing_vector.x >= elem.x else 14.0
                            offset_y = -12.0 if outgoing_vector.y <= elem.y else 12.0

                        lbl_x = elem.x + offset_x
                        lbl_y = elem.y + offset_y
                    else:
                        lbl_x = elem.x
                        lbl_y = elem.y
                    safe_label = _sanitize_svg_text(elem.label)
                    svg_parts.append(
                        f'<text id="lbl_{_sanitize_svg_text(elem.id)}" class="geom-point-label" '
                        f'x="{lbl_x:.2f}" y="{lbl_y:.2f}" text-anchor="middle" dominant-baseline="middle">'
                        f"{safe_label}"
                        f"</text>"
                    )
                    rendered_elements.append(f"lbl_{elem.id}")

        for elem in spec.elements:
            if isinstance(elem, LabelElement):
                # Point names placed by a template keep the bold point-label style.
                label_class = (
                    "geom-point-label" if elem.id.startswith("pt_") else "geom-label"
                )
                svg_parts.append(
                    f'<text id="{_sanitize_svg_text(elem.id)}" class="{label_class}" '
                    f'x="{elem.x:.2f}" y="{elem.y:.2f}" text-anchor="middle" dominant-baseline="middle">'
                    f"{_sanitize_svg_text(elem.text)}</text>"
                )
                rendered_elements.append(elem.id)

        svg_parts.append("</svg>")
        full_svg = "\n".join(svg_parts)
        svg_bytes = full_svg.encode("utf-8")

        return RenderResult(
            is_successful=True,
            output_bytes=svg_bytes,
            mime_type="image/svg+xml",
            width=width,
            height=height,
            rendered_elements=tuple(rendered_elements),
        )
