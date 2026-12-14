"""Conservative SGK-style line schematics without invented measurements."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus

_PATTERNS = (
    (
        "vector_parallelogram",
        r"(?:quy\s+tắc\s+hình\s+bình\s+hành|vect[oơ].{0,35}hình\s+bình\s+hành)",
    ),
    ("ladder", r"thang\s+tựa\s+tường"),
    # "góc hạ" is the angle of depression, not "(đường) vuông góc hạ từ N".
    ("shadow", r"(?:bóng\s+đổ|đo\s+chiều\s+cao|góc\s+nâng|(?<!vuông )góc\s+hạ)"),
    ("trapezoid", r"hình\s+thang"),
    ("parallelogram", r"hình\s+bình\s+hành"),
    ("rectangle", r"hình\s+chữ\s+nhật"),
    ("rhombus", r"hình\s+thoi"),
    ("square", r"hình\s+vuông"),
    ("pentagon", r"ngũ\s+giác"),
    ("hexagon", r"lục\s+giác"),
    ("pascal_triangle", r"tam\s+giác\s+Pascal"),
    ("grid_2x3", r"lưới\s*\$?\s*2\s*(?:[x×]|\\times)\s*3"),
    ("tree_diagram", r"sơ\s+đồ\s+cây|cây\s+xác\s+suất"),
    ("stairs", r"bậc\s+thang|tầng"),
    ("histogram", r"biểu\s+đồ\s+cột"),
    ("sequence_tiles", r"hình\s+ghép\s+từ\s+n\s+ô\s+vuông|ô\s+vuông\s+liên\s+tiếp"),
    ("parallel_projection", r"hình\s+chiếu\s+song\s+song"),
    ("dihedral_angle", r"góc\s+nhị\s+diện"),
)


@dataclass(frozen=True, slots=True)
class ParsedSchematicEvidence:
    """Parsed evidence for a 2D line schematic geometry."""

    template_id: str = "schematic_geometry_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    kind: str = ""
    detail_code: str | None = None
    reason: str | None = None


def parse_schematic_evidence(stem: str) -> ParsedSchematicEvidence:
    """Parse qualitative or standard 2D schematic shape evidence from problem stem."""
    if not re.search(
        r"hình\s+chiếu\s+song\s+song|góc\s+nhị\s+diện", stem, re.I
    ) and re.search(
        r"hình\s+chóp|lăng\s+trụ|tứ\s+diện|\bOxyz\b|đường\s+tròn\s+lượng\s+giác",
        stem,
        re.I,
    ):
        return ParsedSchematicEvidence()
    if re.search(r"hình\s+chiếu\s+song\s+song", stem, re.I) and not re.search(
        r"hình\s+bình\s+hành", stem, re.I
    ):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="parallel_projection",
        )
    if re.search(r"hình\s+bình\s+hành", stem, re.I) and all(
        re.search(rf"\\+overrightarrow\s*\{{\s*{name}\s*\}}", stem)
        for name in ("AB", "DC")
    ):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="directed_parallelogram",
        )
    if re.search(r"lưới\s*\$?\s*4\s*(?:[x×]|\\+times)\s*4", stem, re.I) and re.search(
        r"(?:chẵn|bàn\s+cờ)", stem, re.I
    ):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="checkerboard_4x4",
        )
    if (
        re.search(r"bậc\s+thang", stem, re.I)
        and re.search(r"ô\s+vuông", stem, re.I)
        and re.search(r"2\s*,\s*4\s*,\s*6\s*,\s*8", stem)
    ):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="staircase_tiles_2_4_6_8",
        )
    if (
        re.search(r"hình\s+chữ\s+nhật", stem, re.I)
        and re.search(r"chu\s+vi\s*20\s*cm", stem, re.I)
        and re.search(r"10\s*-\s*x", stem, re.I)
    ):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="perimeter_rectangle_20",
        )
    if re.search(r"cắt\s+bốn\s+hình\s+vuông", stem, re.I) and re.search(
        r"20\s*(?:\\times|×|x)\s*12", stem, re.I
    ):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="open_box_net_20_12",
        )
    unescaped_stem = stem.replace(r"\{", "{").replace(r"\}", "}")
    if (
        re.search(r"mật\s+khẩu", stem, re.I)
        and re.search(r"\{\s*A\s*,\s*B\s*,\s*C\s*\}", unescaped_stem)
        and re.search(r"\{\s*1\s*,\s*2\s*\}", unescaped_stem)
        and re.search(r"sơ\s+đồ\s+cây", stem, re.I)
    ):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="tree_letters_digits_3x2",
        )
    if (
        re.search(r"đồng\s+xu", stem, re.I)
        and re.search(r"xúc\s+xắc", stem, re.I)
        and re.search(r"sơ\s+đồ\s+cây", stem, re.I)
    ):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="tree_coin_die_2x6",
        )
    clean_stem = stem.replace("$", "")
    if re.search(r"hai\s+lần\s+tung\s+đồng\s+xu", clean_stem, re.I) and re.search(
        r"sơ\s+đồ\s+cây", clean_stem, re.I
    ):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="tree_coin_2x2",
        )
    if re.search(r"hai\s+thao\s+tác\s+độc\s+lập", clean_stem, re.I) and re.search(
        r"0[.,]8", clean_stem
    ):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="tree_bernoulli_08",
        )
    if re.search(r"3\s+đỏ\s+2\s+xanh", clean_stem, re.I) and re.search(
        r"không\s+hoàn\s+lại", clean_stem, re.I
    ):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="tree_urn_without_replacement",
        )
    if (
        re.search(r"máy\s+A.*0[.,]6.*máy\s+B", clean_stem, re.I)
        or re.search(r"sản\s+phẩm\s+đến\s+từ\s+máy\s+A", clean_stem, re.I)
    ) and re.search(r"tỷ\s+lệ\s+lỗi", clean_stem, re.I):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="tree_factory_defect",
        )
    if re.search(r"xét\s+nghiệm", clean_stem, re.I) and re.search(
        r"P\(\s*\+\s*\|\s*D\s*\)", clean_stem
    ):
        return ParsedSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="tree_medical_test",
        )
    for kind, pattern in _PATTERNS:
        if re.search(pattern, stem, re.I):
            if kind == "pascal_triangle":
                row = re.search(r"hàng\s*(\d+)|\^\s*(\d+)", stem, re.I)
                if row is None:
                    return ParsedSchematicEvidence()
                row_number = int(row[1] or row[2])
                if not 0 <= row_number <= 8:
                    return ParsedSchematicEvidence()
                kind = f"pascal_triangle_{row_number}"
            return ParsedSchematicEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                kind=kind,
            )
    return ParsedSchematicEvidence()


def _make_binary_tree_2level(
    r_label: str,
    l1_labels: tuple[str, str],
    l2_labels: tuple[str, str, str, str],
) -> tuple[dict[str, tuple[float, float]], tuple[tuple[str, str], ...]]:
    pts = {
        r_label: (150.0, 300.0),
        l1_labels[0]: (350.0, 200.0),
        l1_labels[1]: (350.0, 400.0),
        l2_labels[0]: (550.0, 150.0),
        l2_labels[1]: (550.0, 250.0),
        l2_labels[2]: (550.0, 350.0),
        l2_labels[3]: (550.0, 450.0),
    }
    edges = (
        (r_label, l1_labels[0]),
        (r_label, l1_labels[1]),
        (l1_labels[0], l2_labels[0]),
        (l1_labels[0], l2_labels[1]),
        (l1_labels[1], l2_labels[2]),
        (l1_labels[1], l2_labels[3]),
    )
    return pts, edges


def schematic_geometry(
    kind: str,
) -> tuple[dict[str, tuple[float, float]], tuple[tuple[str, str], ...]]:
    """Generate predefined 2D canvas coordinates and edges for a schematic shape."""
    if kind == "open_box_net_20_12":
        return {}, ()
    if kind == "ladder":
        return (
            {"A": (220, 470), "B": (560, 470), "C": (560, 170)},
            (("A", "B"), ("B", "C"), ("A", "C")),
        )
    if kind == "shadow":
        return (
            {"A": (230, 470), "B": (230, 170), "C": (580, 470)},
            (("A", "B"), ("A", "C"), ("B", "C")),
        )
    pts: dict[str, tuple[float, float]]
    if kind == "trapezoid":
        pts = {
            "A": (300.0, 180.0),
            "B": (500.0, 180.0),
            "C": (610.0, 460.0),
            "D": (190.0, 460.0),
        }
    elif kind in ("parallelogram", "vector_parallelogram", "directed_parallelogram"):
        pts = {
            "A": (240.0, 190.0),
            "B": (520.0, 190.0),
            "C": (610.0, 460.0),
            "D": (330.0, 460.0),
        }
    elif kind == "rhombus":
        pts = {
            "A": (400.0, 150.0),
            "B": (590.0, 310.0),
            "C": (400.0, 470.0),
            "D": (210.0, 310.0),
        }
    elif kind in ("square", "checkerboard_4x4"):
        pts = {
            "A": (250.0, 170.0),
            "B": (550.0, 170.0),
            "C": (550.0, 470.0),
            "D": (250.0, 470.0),
        }
    elif kind in ("rectangle", "perimeter_rectangle_20"):
        pts = {
            "A": (210.0, 210.0),
            "B": (590.0, 210.0),
            "C": (590.0, 430.0),
            "D": (210.0, 430.0),
        }
    elif kind == "pentagon":
        pts = {
            "A": (400, 160),
            "B": (590, 290),
            "C": (520, 500),
            "D": (280, 500),
            "E": (210, 290),
        }
        edges: tuple[tuple[str, str], ...] = (
            ("A", "B"),
            ("B", "C"),
            ("C", "D"),
            ("D", "E"),
            ("E", "A"),
            ("A", "C"),
            ("A", "D"),
            ("B", "D"),
            ("B", "E"),
            ("C", "E"),
        )
        return {k: (float(x), float(y)) for k, (x, y) in pts.items()}, edges
    elif kind == "hexagon":
        pts = {
            "A": (400, 150),
            "B": (570, 250),
            "C": (570, 450),
            "D": (400, 550),
            "E": (230, 450),
            "F": (230, 250),
        }
        edges = (
            ("A", "B"),
            ("B", "C"),
            ("C", "D"),
            ("D", "E"),
            ("E", "F"),
            ("F", "A"),
            ("A", "C"),
            ("A", "D"),
            ("A", "E"),
            ("B", "D"),
            ("B", "E"),
            ("B", "F"),
            ("C", "E"),
            ("C", "F"),
            ("D", "F"),
        )
        return {k: (float(x), float(y)) for k, (x, y) in pts.items()}, edges
    elif kind.startswith("pascal_triangle_"):
        row_count = int(kind.rsplit("_", 1)[1])
        points = {
            f"P{row}{column}": (
                400.0 + (column - row / 2) * 72,
                110.0 + row * 56,
            )
            for row in range(row_count + 1)
            for column in range(row + 1)
        }
        return points, ()
    elif kind == "grid_2x3":
        pts = {
            "P1": (250, 220),
            "P2": (400, 220),
            "P3": (550, 220),
            "P4": (250, 380),
            "P5": (400, 380),
            "P6": (550, 380),
        }
        edges = (
            ("P1", "P2"),
            ("P2", "P3"),
            ("P4", "P5"),
            ("P5", "P6"),
            ("P1", "P4"),
            ("P2", "P5"),
            ("P3", "P6"),
        )
        return {k: (float(x), float(y)) for k, (x, y) in pts.items()}, edges
    elif kind == "tree_letters_digits_3x2":
        tree_pts: dict[str, tuple[float, float]] = {"R": (130.0, 300.0)}
        tree_edges: list[tuple[str, str]] = []
        for letter, first_y in (("A", 140.0), ("B", 300.0), ("C", 460.0)):
            tree_pts[letter] = (320.0, first_y)
            tree_edges.append(("R", letter))
            for digit, offset in (("1", -45.0), ("2", 45.0)):
                leaf = letter + digit
                tree_pts[leaf] = (580.0, first_y + offset)
                tree_edges.append((letter, leaf))
        return tree_pts, tuple(tree_edges)
    elif kind == "tree_coin_die_2x6":
        die_pts: dict[str, tuple[float, float]] = {
            "R": (100.0, 300.0),
            "N": (270.0, 170.0),
            "S": (270.0, 430.0),
        }
        die_edges: list[tuple[str, str]] = [("R", "N"), ("R", "S")]
        for side, first_y in (("N", 70.0), ("S", 330.0)):
            for die_face in range(1, 7):
                leaf = f"{side}{die_face}"
                die_pts[leaf] = (620.0, first_y + (die_face - 1) * 40.0)
                die_edges.append((side, leaf))
        return die_pts, tuple(die_edges)
    elif kind == "tree_coin_2x2":
        return _make_binary_tree_2level("R", ("N", "S"), ("NN", "NS", "SN", "SS"))
    elif kind == "tree_bernoulli_08":
        return _make_binary_tree_2level(
            "R", ("TC", "TB"), ("TCTC", "TCTB", "TBTC", "TBTB")
        )
    elif kind == "tree_urn_without_replacement":
        return _make_binary_tree_2level("R", ("D", "X"), ("DD", "DX", "XD", "XX"))
    elif kind == "tree_factory_defect":
        return _make_binary_tree_2level("R", ("A", "B"), ("AL", "AK", "BL", "BK"))
    elif kind == "tree_medical_test":
        return _make_binary_tree_2level(
            "R", ("D", "D_bar"), ("D_pos", "D_neg", "Dbar_pos", "Dbar_neg")
        )
    elif kind == "triangle_circumcircle_altitude_median":
        pts = {
            "A": (356.0, 126.75),
            "B": (246.0, 390.75),
            "C": (554.0, 390.75),
            "H": (356.0, 390.75),
            "M": (400.0, 390.75),
            "O": (400.0, 300.0),
        }
        edges = (
            ("A", "B"),
            ("A", "C"),
            ("B", "H"),
            ("H", "C"),
            ("A", "H"),
            ("A", "M"),
        )
        return pts, edges
    elif kind == "tree_diagram":
        pts = {
            "R": (180, 300),
            "A": (380, 200),
            "B": (380, 400),
            "A1": (580, 150),
            "A2": (580, 250),
            "B1": (580, 350),
            "B2": (580, 450),
        }
        edges = (
            ("R", "A"),
            ("R", "B"),
            ("A", "A1"),
            ("A", "A2"),
            ("B", "B1"),
            ("B", "B2"),
        )
        return {k: (float(x), float(y)) for k, (x, y) in pts.items()}, edges
    elif kind in ("stairs", "staircase_tiles_2_4_6_8"):
        pts = {
            "S1": (200, 480),
            "S2": (300, 480),
            "S3": (300, 400),
            "S4": (400, 400),
            "S5": (400, 320),
            "S6": (500, 320),
            "S7": (500, 240),
            "S8": (600, 240),
            "S9": (600, 480),
        }
        edges = (
            ("S1", "S2"),
            ("S2", "S3"),
            ("S3", "S4"),
            ("S4", "S5"),
            ("S5", "S6"),
            ("S6", "S7"),
            ("S7", "S8"),
            ("S8", "S9"),
            ("S9", "S1"),
        )
        return {k: (float(x), float(y)) for k, (x, y) in pts.items()}, edges
    elif kind == "histogram":
        pts = {
            "H1": (200, 480),
            "H2": (200, 300),
            "H3": (350, 300),
            "H4": (350, 180),
            "H5": (500, 180),
            "H6": (500, 360),
            "H7": (650, 360),
            "H8": (650, 480),
        }
        edges = (
            ("H1", "H2"),
            ("H2", "H3"),
            ("H3", "H4"),
            ("H4", "H5"),
            ("H5", "H6"),
            ("H6", "H7"),
            ("H7", "H8"),
            ("H8", "H1"),
        )
        return {k: (float(x), float(y)) for k, (x, y) in pts.items()}, edges
    elif kind == "sequence_tiles":
        pts = {
            "T1": (200, 300),
            "T2": (300, 300),
            "T3": (400, 300),
            "T4": (500, 300),
            "T5": (600, 300),
            "B1": (200, 400),
            "B2": (300, 400),
            "B3": (400, 400),
            "B4": (500, 400),
            "B5": (600, 400),
        }
        edges = (
            ("T1", "T5"),
            ("B1", "B5"),
            ("T1", "B1"),
            ("T2", "B2"),
            ("T3", "B3"),
            ("T4", "B4"),
            ("T5", "B5"),
        )
        return {k: (float(x), float(y)) for k, (x, y) in pts.items()}, edges
    elif kind == "parallel_projection":
        pts = {
            "A": (300, 200),
            "B": (200, 350),
            "C": (450, 300),
            "M": (250, 275),
            "Ap": (300, 450),
            "Bp": (200, 520),
            "Cp": (450, 490),
            "Mp": (250, 485),
        }
        edges = (
            ("A", "B"),
            ("B", "C"),
            ("C", "A"),
            ("Ap", "Bp"),
            ("Bp", "Cp"),
            ("Cp", "Ap"),
            ("A", "Ap"),
            ("B", "Bp"),
            ("C", "Cp"),
            ("M", "Mp"),
        )
        return {k: (float(x), float(y)) for k, (x, y) in pts.items()}, edges
    elif kind == "parallel_projection_square":
        pts = {
            "A": (200.0, 160.0),
            "B": (340.0, 160.0),
            "C": (340.0, 300.0),
            "D": (200.0, 300.0),
            "Ap": (296.0, 352.0),
            "Bp": (454.0, 388.0),
            "Cp": (436.0, 492.0),
            "Dp": (278.0, 456.0),
        }
        edges = (
            ("A", "B"),
            ("B", "C"),
            ("C", "D"),
            ("D", "A"),
            ("Ap", "Bp"),
            ("Bp", "Cp"),
            ("Cp", "Dp"),
            ("Dp", "Ap"),
            ("A", "Ap"),
            ("B", "Bp"),
            ("C", "Cp"),
            ("D", "Dp"),
        )
        return {k: (float(x), float(y)) for k, (x, y) in pts.items()}, edges
    elif kind == "dihedral_angle":
        pts = {
            "P1": (200, 200),
            "P2": (600, 200),
            "P3": (600, 450),
            "P4": (200, 450),
            "Q1": (400, 120),
            "Q2": (400, 530),
        }
        edges = (
            ("P1", "P2"),
            ("P2", "P3"),
            ("P3", "P4"),
            ("P4", "P1"),
            ("Q1", "Q2"),
        )
        return {k: (float(x), float(y)) for k, (x, y) in pts.items()}, edges
    else:
        raise ValueError(f"Unknown schematic kind: {kind}")
    edges = (
        ("A", "B"),
        ("B", "C"),
        ("C", "D"),
        ("D", "A"),
    )
    if kind == "vector_parallelogram":
        edges = edges + (("A", "C"),)
    float_pts: dict[str, tuple[float, float]] = {
        k: (float(x), float(y)) for k, (x, y) in pts.items()
    }
    return float_pts, edges
