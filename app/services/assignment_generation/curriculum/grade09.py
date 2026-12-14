"""Grade 9 plane geometry in the order every textbook series teaches it."""

from __future__ import annotations

from app.services.assignment_generation.curriculum.stages import KnowledgeScope, Stage

_CIRCLE_STEPS: tuple[tuple[str, str], ...] = (
    ("đường tròn", r"đường\s+tròn|\(\s*[A-Z]\s*[;)]"),
    ("tiếp tuyến", r"tiếp\s+tuyến|tiếp\s+điểm"),
    ("cát tuyến", r"cát\s+tuyến"),
    ("cung, dây", r"\bcung\b|\bdây\b"),
)
_INSCRIBED_STEPS: tuple[tuple[str, str], ...] = (
    ("đa giác nội tiếp/ngoại tiếp", r"nội\s+tiếp|ngoại\s+tiếp"),
)

STAGES: tuple[Stage, ...] = (
    (
        r"ngoai\s+tiep|noi\s+tiep|goc\s+noi\s+tiep|da\s+giac\s+deu",
        KnowledgeScope(
            "grade9_inscribed",
            "toàn bộ hình học phẳng lớp 9: hệ thức lượng trong tam giác vuông, đường tròn, tiếp "
            "tuyến, cát tuyến, góc nội tiếp, tứ giác nội tiếp, đường tròn ngoại tiếp/nội tiếp",
            "hình khối (hình trụ, hình nón, hình cầu)",
        ),
    ),
    (
        r"duong\s+tron|tiep\s+tuyen|cung\s+va\s+day|vi\s+tri\s+tuong\s+doi|goc\s+o\s+tam|"
        r"do\s+dai\s+cung|hinh\s+quat|hinh\s+vanh\s+khan",
        KnowledgeScope(
            "grade9_circle",
            "đường tròn, dây, cung, góc ở tâm, tiếp tuyến, hai tiếp tuyến cắt nhau, vị trí tương "
            "đối, cùng hệ thức lượng trong tam giác vuông, tam giác đồng dạng, Pythagore đã học",
            "góc nội tiếp, tứ giác nội tiếp, đường tròn ngoại tiếp/nội tiếp tam giác (chương sau)",
            _INSCRIBED_STEPS,
        ),
    ),
    (
        r"he\s+thuc\s+luong|ti\s+so\s+luong\s+giac|tam\s+giac\s+vuong|giai\s+tam\s+giac",
        KnowledgeScope(
            "grade9_right_triangle",
            "tam giác vuông, đường cao, hình chiếu, trung tuyến, phân giác, song song, tỉ số "
            "lượng giác của góc nhọn, hệ thức lượng, cùng tam giác đồng dạng, Pythagore, Thales "
            "đã học ở lớp 8",
            "đường tròn, tiếp tuyến, cát tuyến, góc nội tiếp, tứ giác nội tiếp (các chương sau)",
            _CIRCLE_STEPS + _INSCRIBED_STEPS,
        ),
    ),
)
