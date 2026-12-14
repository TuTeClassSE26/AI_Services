"""Subject detection shared by rubric generation and grading."""

import re

# A problem written with formulas ($...$, LaTeX commands) is taken as math when no subject is given.
_FORMULA_HINT = re.compile(
    r"\$|\\(?:frac|sqrt|int|sum|lim|vec|overline|widehat|log|sin|cos|tan)\b"
)


def normalize_subject(subject: str | None, problem: str | None = None) -> str:
    """Map a free-form subject name to a rule set key (math, physics, chemistry, science, biology,
    informatics, literature, foreign_language, social or generic).

    With no subject, a problem written with formulas is math and any other is generic: a missing
    subject must not put an essay or a history question under math rules.
    """
    text = (subject or "").strip().lower()
    if not text:
        return "math" if problem is None or _FORMULA_HINT.search(problem) else "generic"
    if "khoa học tự nhiên" in text or "khoa hoc tu nhien" in text or text == "khtn":
        return "science"
    if any(
        key in text
        for key in ("toán", "toan", "math", "đại số", "hình học", "giải tích")
    ):
        return "math"
    if any(
        key in text
        for key in (
            "lịch sử",
            "lich su",
            "địa",
            "dia ly",
            "dia li",
            "gdcd",
            "công dân",
            "cong dan",
            "kinh tế",
            "pháp luật",
            "history",
            "geograph",
            "civic",
            "xã hội",
        )
    ):
        return "social"
    if "tiếng việt" in text or "tieng viet" in text:
        return "literature"
    if any(
        key in text
        for key in (
            "tiếng ",
            "tieng ",
            "anh văn",
            "ngoại ngữ",
            "ngoai ngu",
            "english",
            "french",
            "japanese",
            "chinese",
        )
    ):
        return "foreign_language"
    if any(key in text for key in ("văn", "ngu van", "van hoc", "literature")):
        return "literature"
    if any(key in text for key in ("lý", "lí", "vật ly", "vat ly", "physic")):
        return "physics"
    if any(key in text for key in ("hóa", "hoá", "hoa hoc", "chem")):
        return "chemistry"
    if any(key in text for key in ("sinh", "biolog")):
        return "biology"
    if any(
        key in text
        for key in ("tin học", "tin hoc", "informatic", "computer", "lập trình")
    ):
        return "informatics"
    return "generic"
