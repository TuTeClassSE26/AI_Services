"""Fold Vietnamese text for keyword rules: no accents, single spaces, lower case."""

from __future__ import annotations

import re
import unicodedata


def fold(text: str | None) -> str:
    """Return ``text`` without diacritics, with ``đ`` as ``d``, single-spaced and case-folded.

    Args:
        text: Any Vietnamese text, or None.

    Returns:
        The folded text ("Hình chóp đều" → "hinh chop deu"); "" for None.
    """
    normalized = (
        unicodedata.normalize("NFC", text or "").replace("đ", "d").replace("Đ", "D")
    )
    decomposed = unicodedata.normalize("NFD", normalized)
    plain = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", plain).casefold()
