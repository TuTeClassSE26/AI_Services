"""Grade 11 solid geometry: parallel relations come before perpendicularity."""

from __future__ import annotations

from app.services.assignment_generation.curriculum.stages import KnowledgeScope, Stage

STAGES: tuple[Stage, ...] = (
    (
        r"vuong\s+goc|khoang\s+cach|goc\s+giua|nhi\s+dien|the\s+tich",
        KnowledgeScope(
            "grade11_perpendicular",
            "quan hệ song song và quan hệ vuông góc trong không gian: góc giữa đường thẳng và mặt "
            "phẳng, góc nhị diện, khoảng cách, thể tích khối chóp/lăng trụ",
            "phương pháp tọa độ Oxyz (lớp 12)",
            (("tọa độ Oxyz", r"\boxyz\b|tọa\s+độ"),),
        ),
    ),
    (
        r"song\s+song|giao\s+tuyen|thiet\s+dien|dai\s+cuong|hinh\s+chieu\s+song\s+song",
        KnowledgeScope(
            "grade11_parallel",
            "điểm, đường thẳng, mặt phẳng, giao tuyến, giao điểm, thiết diện, quan hệ song song, "
            "phép chiếu song song",
            "góc giữa đường thẳng và mặt phẳng, khoảng cách, góc nhị diện, thể tích (chương quan "
            "hệ vuông góc, học sau)",
            (
                ("quan hệ vuông góc", r"vuông\s+góc"),
                ("hình chiếu vuông góc", r"hình\s+chiếu\s+của"),
            ),
        ),
    ),
)
