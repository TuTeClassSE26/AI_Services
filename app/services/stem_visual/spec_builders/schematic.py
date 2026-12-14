"""Plane schematics drawn from a named shape (circle, square, triangle, ...)."""

from __future__ import annotations

import math

from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    ProblemData,
    RightAngleMarkerElement,
    SegmentElement,
    SegmentObject,
    TypedSpecElement,
    ViewportLayout,
)


def build_schematic_geometry(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a schematic geometry figure."""
    assert (
        problem_data.domain == "math.schematic_geometry"
        and problem_data.schematic_kind is not None
    )
    from app.services.stem_visual.templates.schematic import (
        schematic_geometry,
    )

    points, _ = schematic_geometry(problem_data.schematic_kind)
    if problem_data.schematic_kind == "open_box_net_20_12":

        def net_line(
            name: str,
            path: tuple[tuple[float, float], ...],
            dashed: bool = False,
        ) -> None:
            elements.append(
                PolylineElement(
                    id=f"curve_{name}",
                    points=path,
                    style="dashed" if dashed else "solid",
                )
            )

        # A 20:12 sheet with four equal symbolic x-by-x cuts.
        net_line(
            "net_outline",
            (
                (228, 100),
                (572, 100),
                (572, 148),
                (620, 148),
                (620, 292),
                (572, 292),
                (572, 340),
                (228, 340),
                (228, 292),
                (180, 292),
                (180, 148),
                (228, 148),
                (228, 100),
            ),
        )
        for name, path in (
            (
                "top_left_cut",
                (
                    (180, 100),
                    (228, 100),
                    (228, 148),
                    (180, 148),
                    (180, 100),
                ),
            ),
            (
                "top_right_cut",
                (
                    (572, 100),
                    (620, 100),
                    (620, 148),
                    (572, 148),
                    (572, 100),
                ),
            ),
            (
                "bottom_left_cut",
                (
                    (180, 292),
                    (228, 292),
                    (228, 340),
                    (180, 340),
                    (180, 292),
                ),
            ),
            (
                "bottom_right_cut",
                (
                    (572, 292),
                    (620, 292),
                    (620, 340),
                    (572, 340),
                    (572, 292),
                ),
            ),
        ):
            net_line(name, path, True)
        for fold_name, fold_path in (
            ("fold_top", ((228, 148), (572, 148))),
            ("fold_bottom", ((228, 292), (572, 292))),
            ("fold_left", ((228, 148), (228, 292))),
            ("fold_right", ((572, 148), (572, 292))),
        ):
            net_line(fold_name, fold_path, True)
        elements.extend(
            (
                LabelElement(id="lbl_net_width", x=400, y=80, text="20"),
                LabelElement(id="lbl_net_height", x=650, y=220, text="12"),
                LabelElement(id="lbl_cut_x", x=203, y=126, text="x"),
            )
        )
        # Separate open box: top rim, visible walls and base edges.
        net_line(
            "box_rim",
            ((280, 430), (450, 430), (530, 390), (360, 390), (280, 430)),
        )
        net_line("box_front", ((280, 430), (280, 505), (450, 505), (450, 430)))
        net_line("box_right", ((450, 430), (450, 505), (530, 465), (530, 390)))
        net_line("box_back_hidden", ((360, 390), (360, 465), (280, 505)), True)
        net_line("box_bottom_hidden", ((360, 465), (530, 465)), True)
        return
    if problem_data.schematic_kind in (
        "grid_2x3",
        "checkerboard_4x4",
        "staircase_tiles_2_4_6_8",
    ):
        row_lengths: tuple[int, ...]
        if problem_data.schematic_kind == "grid_2x3":
            row_lengths = (3, 3)
            cell_size = 105.0
            origin_y = 170.0
        elif problem_data.schematic_kind == "checkerboard_4x4":
            row_lengths = (4, 4, 4, 4)
            cell_size = 82.0
            origin_y = 125.0
        else:
            row_lengths = (2, 4, 6, 8)
            cell_size = 48.0
            origin_y = 140.0
        for row, length in enumerate(row_lengths):
            origin_x = 400.0 - length * cell_size / 2
            for column in range(length):
                left = origin_x + column * cell_size
                top = origin_y + row * cell_size
                right = left + cell_size
                bottom = top + cell_size
                elements.append(
                    PolylineElement(
                        id=f"cell_{row}_{column}",
                        points=(
                            (left, top),
                            (right, top),
                            (right, bottom),
                            (left, bottom),
                            (left, top),
                        ),
                    )
                )
                if problem_data.schematic_kind == "grid_2x3":
                    elements.append(
                        LabelElement(
                            id=f"lbl_cell_{row}_{column}",
                            text=str(row * length + column + 1),
                            x=left + cell_size / 2,
                            y=top + cell_size / 2,
                        )
                    )
                elif (
                    problem_data.schematic_kind == "checkerboard_4x4"
                    and (row + column) % 2 == 0
                ):
                    for offset in (16.0, 34.0, 52.0):
                        elements.append(
                            PolylineElement(
                                id=f"hatch_{row}_{column}_{int(offset)}",
                                points=(
                                    (left + offset, top + 8),
                                    (left + offset + 18, top + 26),
                                ),
                            )
                        )
        return
    is_pascal = problem_data.schematic_kind.startswith("pascal_triangle_")
    for name, (x, y) in points.items():
        if is_pascal:
            row = int(name[1])
            column = int(name[2])
            elements.append(
                PointElement(
                    id=f"p_{name}",
                    x=x,
                    y=y,
                    visible=False,
                    bindings=(name,),
                )
            )
            elements.append(
                LabelElement(
                    id=f"lbl_{name}",
                    text=str(math.comb(row, column)),
                    x=x,
                    y=y,
                )
            )
            continue
        custom_pt_labels = {
            "R": "R",
            "D_bar": "D̄",
            "D_pos": "+",
            "D_neg": "-",
            "Dbar_pos": "+",
            "Dbar_neg": "-",
            "AL": "A, Lỗi",
            "AK": "A, Tốt",
            "BL": "B, Lỗi",
            "BK": "B, Tốt",
            "DD": "ĐĐ",
            "DX": "ĐX",
            "XD": "XĐ",
            "XX": "XX",
            "D": "Đ",
            "X": "X",
            "TC": "TC",
            "TB": "TB",
            "TCTC": "TC,TC",
            "TCTB": "TC,TB",
            "TBTC": "TB,TC",
            "TBTB": "TB,TB",
        }
        if name in custom_pt_labels:
            pt_label = custom_pt_labels[name]
        elif name.endswith("p") and len(name) > 1:
            pt_label = name[:-1] + "'"
        else:
            pt_label = name
        elements.append(
            PointElement(
                id=f"p_{name}",
                x=x,
                y=y,
                label=pt_label,
                bindings=(name,),
            )
        )
    if is_pascal:
        last_row = int(problem_data.schematic_kind.rsplit("_", 1)[1])
        left = 400.0 - last_row * 36.0 - 24.0
        right = 400.0 + last_row * 36.0 + 24.0
        top = 110.0 + last_row * 56.0 - 20.0
        bottom = top + 40.0
        elements.append(
            PolylineElement(
                id="outline_pascal_row",
                points=(
                    (left, top),
                    (right, top),
                    (right, bottom),
                    (left, bottom),
                    (left, top),
                ),
            )
        )
    for obj in problem_data.objects:
        if isinstance(obj, SegmentObject):
            start, end = obj.endpoints
            elements.append(
                SegmentElement(
                    id=f"s_{obj.id}",
                    from_point=f"p_{start}",
                    to_point=f"p_{end}",
                    bindings=(obj.id,),
                )
            )
    if problem_data.schematic_kind == "perimeter_rectangle_20":
        elements.extend(
            (
                LabelElement(id="lbl_side_x", text="x", x=390, y=185),
                LabelElement(
                    id="lbl_side_10_minus_x",
                    text="10-x",
                    x=610,
                    y=320,
                ),
            )
        )
    if problem_data.schematic_kind == "directed_parallelogram":
        for start, end in (("A", "B"), ("D", "C")):
            first_x, first_y = points[start]
            last_x, last_y = points[end]
            seg_len = math.hypot(last_x - first_x, last_y - first_y)
            tip = (
                round(last_x - 15 * (last_x - first_x) / seg_len, 2),
                round(last_y - 15 * (last_y - first_y) / seg_len, 2),
            )
            elements.extend(
                (
                    PointElement(
                        id=f"p_vector_{start}{end}_tip",
                        x=tip[0],
                        y=tip[1],
                        visible=False,
                    ),
                    SegmentElement(
                        id=f"s_vector_{start}{end}",
                        from_point=f"p_{start}",
                        to_point=f"p_vector_{start}{end}_tip",
                        arrow_end=True,
                    ),
                )
            )
            unit_x = (last_x - first_x) / seg_len
            unit_y = (last_y - first_y) / seg_len
            for side in (-1, 1):
                elements.append(
                    PolylineElement(
                        id=f"curve_vector_{start}{end}_wing_{side + 1}",
                        points=(
                            (
                                round(
                                    tip[0] - 14 * unit_x + side * 9 * unit_y,
                                    2,
                                ),
                                round(
                                    tip[1] - 14 * unit_y - side * 9 * unit_x,
                                    2,
                                ),
                            ),
                            tip,
                        ),
                    )
                )
    if problem_data.schematic_kind == "vector_parallelogram":
        for end in ("B", "C", "D"):
            ax, ay = points["A"]
            bx, by = points[end]
            distance = math.hypot(bx - ax, by - ay)
            ux, uy = (bx - ax) / distance, (by - ay) / distance
            for side in (-1, 1):
                name = f"arrow_{end}_{side + 1}"
                elements.append(
                    PointElement(
                        id=f"p_{name}",
                        x=round(bx - 17 * ux + side * 7 * uy, 2),
                        y=round(by - 17 * uy - side * 7 * ux, 2),
                        bindings=(name,),
                    )
                )
                elements.append(
                    SegmentElement(
                        id=f"s_{name}",
                        from_point=f"p_{name}",
                        to_point=f"p_{end}",
                        bindings=(name,),
                    )
                )
    if problem_data.schematic_kind == "triangle_circumcircle_altitude_median":
        circle_pts = tuple(
            (
                round(400.0 + 178.75 * math.cos(2 * math.pi * k / 64), 2),
                round(300.0 + 178.75 * math.sin(2 * math.pi * k / 64), 2),
            )
            for k in range(65)
        )
        elements.append(PolylineElement(id="curve_circumcircle", points=circle_pts))
        elements.append(
            RightAngleMarkerElement(
                id="ram_AH_HC",
                vertex="p_H",
                arm1="s_AH",
                arm2="s_HC",
                bindings=("RA_H",),
            )
        )
    tree_branch_labels = {
        "tree_coin_2x2": ("1/2", "1/2", "1/2", "1/2", "1/2", "1/2"),
        "tree_bernoulli_08": ("0.8", "0.2", "0.8", "0.2", "0.8", "0.2"),
        "tree_urn_without_replacement": (
            "3/5",
            "2/5",
            "2/4",
            "2/4",
            "3/4",
            "1/4",
        ),
        "tree_factory_defect": (
            "0.6",
            "0.4",
            "0.02",
            "0.98",
            "0.05",
            "0.95",
        ),
        "tree_medical_test": ("0.02", "0.98", "0.9", "0.1", "0.1", "0.9"),
    }
    if problem_data.schematic_kind in tree_branch_labels:
        lbls = tree_branch_labels[problem_data.schematic_kind]
        coords = (
            (235.0, 235.0),
            (235.0, 365.0),
            (445.0, 165.0),
            (445.0, 235.0),
            (445.0, 365.0),
            (445.0, 435.0),
        )
        for idx, (lx, ly) in enumerate(coords):
            elements.append(
                LabelElement(
                    id=f"lbl_prob_{idx}",
                    text=lbls[idx],
                    x=lx,
                    y=ly,
                )
            )
