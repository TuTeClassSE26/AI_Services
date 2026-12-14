"""Grade 10: triangle relations before vectors, vectors before coordinates in the plane."""

from __future__ import annotations

from app.services.assignment_generation.curriculum.stages import KnowledgeScope, Stage

# Elements of a figure description (summary words) that need coordinates in the plane.
_COORDINATE_STEPS: tuple[tuple[str, str], ...] = (
    ("hệ trục tọa độ", r"hệ\s+trục\s+oxy|\boxy\b|tọa\s+độ"),
    ("phương trình đường thẳng", r"đường\s+thẳng\s+\S+\s*:"),
    ("phương trình đường tròn", r"đường\s+tròn\s+\(\S+\)\s+tâm\s+\S+\("),
    ("đường conic", r"\belip\b|hypebol|parabol\s+\("),
)

STAGES: tuple[Stage, ...] = (
    (
        r"phuong\s+phap\s+toa\s+do|toa\s+do\s+trong\s+mat\s+phang|phuong\s+trinh\s+duong|"
        r"duong\s+conic|\belip\b|hypebol",
        KnowledgeScope(
            "grade10_coordinates",
            "tọa độ điểm và vectơ trong mặt phẳng Oxy, phương trình đường thẳng, khoảng cách, góc "
            "giữa hai đường thẳng, phương trình đường tròn, ba đường conic, cùng vectơ, hệ thức "
            "lượng trong tam giác và hình học phẳng đã học",
            "hình học không gian (lớp 11)",
        ),
    ),
    (
        r"\bvec\s*-?\s*to\b|tich\s+vo\s+huong",
        KnowledgeScope(
            "grade10_vectors",
            "vectơ, tổng và hiệu hai vectơ, tích của vectơ với một số, tích vô hướng, cùng hệ thức "
            "lượng trong tam giác và hình học phẳng đã học",
            "phương trình đường thẳng, phương trình đường tròn, đường conic trong mặt phẳng tọa "
            "độ (chương sau)",
            _COORDINATE_STEPS[1:],
        ),
    ),
    (
        r"he\s+thuc\s+luong\s+trong\s+tam\s+giac(?!\s+vuong)|giai\s+tam\s+giac|"
        r"dinh\s+(?:li|ly)\s+(?:sin|co\s*-?\s*sin)|gia\s+tri\s+luong\s+giac\s+cua\s+mot\s+goc",
        KnowledgeScope(
            "grade10_triangle",
            "giá trị lượng giác của góc từ 0° đến 180°, định lí côsin, định lí sin, công thức diện "
            "tích tam giác, bán kính đường tròn ngoại tiếp/nội tiếp, giải tam giác, cùng toàn bộ "
            "hình học phẳng lớp 8, 9 (đồng dạng, Pythagore, đường tròn, tiếp tuyến)",
            "vectơ và tọa độ trong mặt phẳng (chương sau)",
            _COORDINATE_STEPS + (("vectơ", r"vectơ|vecto"),),
        ),
    ),
)
