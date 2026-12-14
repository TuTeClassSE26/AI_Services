"""Grade 12 coordinates in space: vectors and points before planes, lines and spheres."""

from __future__ import annotations

from app.services.assignment_generation.curriculum.stages import KnowledgeScope, Stage

STAGES: tuple[Stage, ...] = (
    (
        r"phuong\s+phap\s+toa\s+do\s+trong\s+khong\s+gian|phuong\s+trinh\s+(?:cua\s+)?"
        r"(?:mat\s+phang|duong\s+thang|mat\s+cau)",
        KnowledgeScope(
            "grade12_space_equations",
            "tọa độ điểm và vectơ trong không gian, phương trình mặt phẳng, đường thẳng, mặt cầu, "
            "góc và khoảng cách trong Oxyz, cùng hình học không gian lớp 11",
            "kiến thức ngoài chương trình phổ thông",
        ),
    ),
    (
        r"vec\s*-?\s*to\s+(?:va\s+he\s+truc\s+toa\s+do\s+)?trong\s+khong\s+gian|"
        r"he\s+truc\s+toa\s+do\s+trong\s+khong\s+gian|toa\s+do\s+(?:cua\s+)?vec\s*-?\s*to",
        KnowledgeScope(
            "grade12_space_vectors",
            "vectơ trong không gian, hệ trục tọa độ Oxyz, tọa độ điểm và vectơ, biểu thức tọa độ "
            "của các phép toán vectơ, tích vô hướng, cùng hình học không gian lớp 11",
            "phương trình mặt phẳng, đường thẳng, mặt cầu (chương phương pháp tọa độ, học sau)",
            (
                ("phương trình mặt phẳng", r"mặt\s+phẳng\s+\(\S+\)\s*:"),
                ("phương trình đường thẳng", r"đường\s+thẳng\s+\S+\s+qua\s*\("),
                ("phương trình mặt cầu", r"mặt\s+cầu"),
            ),
        ),
    ),
)
