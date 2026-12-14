"""Which kind of structured description a question's figure needs (from its wording)."""

from __future__ import annotations

import re
import unicodedata

_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "oxyz",
        re.compile(
            r"\boxyz\b|toa\s+do\s+trong\s+khong\s+gian|mat\s+cau\s*\(\s*s\s*\)|\(\s*-?\d+\s*;\s*-?\d+\s*;\s*-?\d+\s*\)"
        ),
    ),
    (
        "graph",
        re.compile(
            r"tich\s+phan|dien\s+tich\s+hinh\s+phang|hinh\s+phang\s+gioi\s+han|tron\s+xoay\s+.*(?:quay|truc\s+ox)|do\s+thi\s+(?:cua\s+)?ham\s+so"
        ),
    ),
    (
        "solid",
        re.compile(
            r"hinh\s+chop|lang\s+tru|tu\s+dien|hinh\s+hop|lap\s+phuong|khoi\s+chop|khoi\s+da\s+dien"
        ),
    ),
    (
        "round",
        re.compile(
            r"hinh\s+(?:tru|non|cau)\b|khoi\s+(?:tru|non|cau)\b|nua\s+hinh\s+cau|non\s+cut|qua\s+(?:bong|cau)|coc\b|phieu|bon\s+nuoc"
        ),
    ),
    (
        "oxy",
        re.compile(
            r"\boxy\b|mat\s+phang\s+toa\s+do|\belip\b|hypebol|vec\s*-?\s*to|\(\s*-?\d+(?:[.,]\d+)?\s*;\s*-?\d+(?:[.,]\d+)?\s*\)|phuong\s+trinh\s+duong\s+(?:thang|tron)"
        ),
    ),
)


def _folded(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(
        ch for ch in decomposed if unicodedata.category(ch) != "Mn"
    ).casefold()


def guess_kind(text: str) -> str | None:
    """round / solid / oxy / oxyz / graph for a figure the wording templates may not draw."""
    folded = _folded(text.replace("$", " ").replace("\\", " "))
    return next((kind for kind, pattern in _RULES if pattern.search(folded)), None)
