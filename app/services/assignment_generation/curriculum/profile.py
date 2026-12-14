"""What one grade expects of a figure item: the exam it imitates and how much it builds."""

from __future__ import annotations

from dataclasses import dataclass

# The lowest grade that gets generated figures (primary figures are other families).
MIN_VISUAL_GRADE = 6


@dataclass(frozen=True, slots=True)
class GradeProfile:
    """The grade-dependent part of the level rules.

    Attributes:
        grade: School grade (1-12), or None when the request names none.
        exam: The exam a "Vận dụng cao" item of this grade imitates, written for the model.
        relief: How many construction steps and element kinds a figure of this grade may
            have fewer than the reference levels (set for grades 9-12). Lower secondary
            figures are smaller, so the same level asks for less construction.
    """

    grade: int | None
    exam: str
    relief: int = 0


_EXAMS: dict[int, str] = {
    6: "đề kiểm tra cuối học kì lớp 6",
    7: "đề kiểm tra cuối học kì lớp 7",
    8: "đề kiểm tra cuối học kì lớp 8",
    9: "đề thi tuyển sinh vào lớp 10",
    10: "đề kiểm tra cuối học kì lớp 10",
    11: "đề kiểm tra cuối học kì lớp 11",
    12: "đề thi tốt nghiệp THPT",
}


def grade_profile(grade: int | None) -> GradeProfile:
    """The profile of ``grade``; a neutral profile when the grade is unknown.

    Args:
        grade: School grade, or None.

    Returns:
        The grade's exam and construction relief.
    """
    if grade is None or grade not in _EXAMS:
        return GradeProfile(grade, "đề kiểm tra cùng khối lớp")
    return GradeProfile(grade, _EXAMS[grade], relief=1 if grade <= 8 else 0)
