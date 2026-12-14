"""Triangles: right and general triangles with their given sides, angles and marks.

The default figure: drawn when no builder of the problem's domain fits.
"""

from __future__ import annotations

import math

from app.schemas.stem_visual import (
    AngleValueConstraint,
    LabelElement,
    LengthConstraint,
    PointElement,
    PointObject,
    PolylineElement,
    ProblemData,
    RightAngleConstraint,
    RightAngleMarkerElement,
    SegmentElement,
    SegmentObject,
    TriangleObject,
    TypedSpecElement,
    ViewportLayout,
)


def build_triangle(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a triangle with its points, sides, given lengths and angle marks."""
    tri_obj = next(
        (o for o in problem_data.objects if isinstance(o, TriangleObject)),
        None,
    )
    right_constraint = next(
        (c for c in problem_data.constraints if isinstance(c, RightAngleConstraint)),
        None,
    )
    angle_constraint = next(
        (c for c in problem_data.constraints if isinstance(c, AngleValueConstraint)),
        None,
    )

    length_map: dict[str, float] = {}
    length_unit_map: dict[str, str] = {}
    for c in problem_data.constraints:
        if isinstance(c, LengthConstraint):
            length_map[c.target] = c.value
            length_unit_map[c.target] = c.unit

    unknown_targets = {u.target for u in problem_data.unknowns}

    if tri_obj and (right_constraint or angle_constraint):
        point_coords: dict[str, tuple[float, float]] = {}

        if right_constraint:
            right_v = right_constraint.vertex
            other_vs = [v for v in tri_obj.vertices if v != right_v]

            if len(other_vs) == 2:
                v_vertical = other_vs[0]
                v_horizontal = other_vs[1]

                leg_vert_len = 300.0
                leg_horiz_len = 400.0

                seg_vert_name = f"{right_v}{v_vertical}"
                seg_vert_name_rev = f"{v_vertical}{right_v}"
                seg_horiz_name = f"{right_v}{v_horizontal}"
                seg_horiz_name_rev = f"{v_horizontal}{right_v}"

                vert_val = length_map.get(seg_vert_name) or length_map.get(
                    seg_vert_name_rev
                )
                horiz_val = length_map.get(seg_horiz_name) or length_map.get(
                    seg_horiz_name_rev
                )

                if vert_val and horiz_val and vert_val > 0 and horiz_val > 0:
                    ratio = vert_val / horiz_val
                    if ratio > 1.0:
                        leg_vert_len = 380.0
                        leg_horiz_len = max(150.0, min(450.0, 380.0 / ratio))
                    else:
                        leg_horiz_len = 420.0
                        leg_vert_len = max(150.0, min(380.0, 420.0 * ratio))

                point_coords[right_v] = (0.0, 0.0)
                point_coords[v_horizontal] = (leg_horiz_len, 0.0)
                point_coords[v_vertical] = (0.0, -leg_vert_len)

        elif angle_constraint:
            angle_v = angle_constraint.target
            other_vs = [v for v in tri_obj.vertices if v != angle_v]

            if len(other_vs) == 2:
                v_horiz = other_vs[0]
                v_slanted = other_vs[1]

                seg_h_name = f"{angle_v}{v_horiz}"
                seg_h_name_rev = f"{v_horiz}{angle_v}"
                seg_s_name = f"{angle_v}{v_slanted}"
                seg_s_name_rev = f"{v_slanted}{angle_v}"

                h_val = (
                    length_map.get(seg_h_name)
                    or length_map.get(seg_h_name_rev)
                    or 300.0
                )
                s_val = (
                    length_map.get(seg_s_name)
                    or length_map.get(seg_s_name_rev)
                    or 300.0
                )

                pixel_scale = 350.0 / max(h_val, s_val, 1.0)
                h_px = h_val * pixel_scale
                s_px = s_val * pixel_scale

                rad = math.radians(angle_constraint.value)
                point_coords[angle_v] = (0.0, 0.0)
                point_coords[v_horiz] = (h_px, 0.0)
                point_coords[v_slanted] = (
                    s_px * math.cos(rad),
                    -s_px * math.sin(rad),
                )

        # Center into 800x600 viewport
        min_x = min(c[0] for c in point_coords.values())
        max_x = max(c[0] for c in point_coords.values())
        min_y = min(c[1] for c in point_coords.values())
        max_y = max(c[1] for c in point_coords.values())

        center_x = (min_x + max_x) / 2.0
        center_y = (min_y + max_y) / 2.0

        offset_x = 400.0 - center_x
        offset_y = 300.0 - center_y

        for pt_id, raw_c in point_coords.items():
            elements.append(
                PointElement(
                    id=f"p_{pt_id}",
                    x=round(raw_c[0] + offset_x, 1),
                    y=round(raw_c[1] + offset_y, 1),
                    label=pt_id,
                    bindings=(pt_id,),
                )
            )

        for obj in problem_data.objects:
            if isinstance(obj, SegmentObject):
                p1, p2 = obj.endpoints
                seg_name = f"{p1}{p2}"
                seg_name_rev = f"{p2}{p1}"

                label_val = None
                if seg_name in unknown_targets or seg_name_rev in unknown_targets:
                    label_val = "?"
                elif seg_name in length_map or seg_name_rev in length_map:
                    val = length_map.get(seg_name, length_map.get(seg_name_rev, 0.0))
                    unit = length_unit_map.get(
                        seg_name, length_unit_map.get(seg_name_rev, "")
                    )
                    val_str = f"{int(val)}" if val.is_integer() else f"{val}"
                    label_val = f"{val_str} {unit}" if unit else val_str

                seg_bindings = [obj.id]
                if seg_name in length_map or seg_name_rev in length_map:
                    matching_c = next(
                        (
                            c
                            for c in problem_data.constraints
                            if isinstance(c, LengthConstraint)
                            and (c.target == seg_name or c.target == seg_name_rev)
                        ),
                        None,
                    )
                    if matching_c:
                        seg_bindings.append(matching_c.id)

                elements.append(
                    SegmentElement(
                        id=f"s_{obj.id}",
                        from_point=f"p_{p1}",
                        to_point=f"p_{p2}",
                        label=label_val,
                        bindings=tuple(seg_bindings),
                    )
                )

        if right_constraint:
            right_v = right_constraint.vertex
            other_vs = [v for v in tri_obj.vertices if v != right_v]
            v_vertical, v_horizontal = other_vs[0], other_vs[1]

            def find_segment_id(p_start: str, p_end: str) -> str:
                for obj in problem_data.objects:
                    if isinstance(obj, SegmentObject):
                        e1, e2 = obj.endpoints
                        if (e1 == p_start and e2 == p_end) or (
                            e1 == p_end and e2 == p_start
                        ):
                            return obj.id
                return f"{p_start}{p_end}"

            arm1_seg_id = find_segment_id(right_v, v_vertical)
            arm2_seg_id = find_segment_id(right_v, v_horizontal)

            elements.append(
                RightAngleMarkerElement(
                    id=f"ram_{right_constraint.id}",
                    vertex=f"p_{right_v}",
                    arm1=f"s_{arm1_seg_id}",
                    arm2=f"s_{arm2_seg_id}",
                    bindings=(right_constraint.id,),
                )
            )
        elif angle_constraint:
            # The SAS angle is a given quantity: show its arc and measure.
            origin = point_coords[angle_constraint.target]
            theta = math.radians(angle_constraint.value)
            radius = 28.0
            arc = tuple(
                (
                    round(
                        origin[0] + offset_x + radius * math.cos(theta * i / 16),
                        1,
                    ),
                    round(
                        origin[1] + offset_y - radius * math.sin(theta * i / 16),
                        1,
                    ),
                )
                for i in range(17)
            )
            value = angle_constraint.value
            measure = f"{int(value) if value.is_integer() else value:g}°"
            elements.append(
                PolylineElement(
                    id=f"arc_{angle_constraint.id}",
                    points=arc,
                    bindings=(angle_constraint.id,),
                )
            )
            elements.append(
                LabelElement(
                    id=f"angle_{angle_constraint.id}",
                    text=measure,
                    x=round(origin[0] + offset_x + 63 * math.cos(theta / 2), 1),
                    y=round(origin[1] + offset_y - 63 * math.sin(theta / 2), 1),
                    bindings=(angle_constraint.id,),
                )
            )

    else:
        point_objs = [o for o in problem_data.objects if isinstance(o, PointObject)]
        for idx, pt in enumerate(point_objs):
            angle = (2 * math.pi * idx) / max(len(point_objs), 1) - math.pi / 2
            px = round(400.0 + 200.0 * math.cos(angle), 1)
            py = round(300.0 + 200.0 * math.sin(angle), 1)
            elements.append(
                PointElement(
                    id=f"p_{pt.id}",
                    x=px,
                    y=py,
                    label=pt.id,
                    bindings=(pt.id,),
                )
            )

        for obj in problem_data.objects:
            if isinstance(obj, SegmentObject):
                p1, p2 = obj.endpoints
                elements.append(
                    SegmentElement(
                        id=f"s_{obj.id}",
                        from_point=f"p_{p1}",
                        to_point=f"p_{p2}",
                        label=None,
                        bindings=(obj.id,),
                    )
                )
