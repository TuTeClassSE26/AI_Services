"""Restore LaTeX commands that JSON decoding turned into control characters.

A model that writes ``\ne`` with one backslash inside its JSON answer produces a
newline followed by ``e``. ``\times``, ``\frac``, ``\beta`` and ``\right`` break the
same way through TAB, FORMFEED, BACKSPACE and CARRIAGE RETURN.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

_MATH = re.compile(r"\$\$[\s\S]*?\$\$|\$[^$]*\$|\\\([\s\S]*?\\\)")

# Each command is listed without its first letter, which became the control character.
_ALWAYS = (
    ("\t", "t", "ext|extbf|imes|heta|an|riangle|au|o|op|ilde|frac"),
    ("\f", "f", "rac|orall"),
    ("\x08", "b", "eta|ar|egin|ig|inom|oxed|ot|ullet|ecause"),
    ("\r", "r", "ight|ightarrow|ho|angle"),
)
# A newline is ordinary text in display math, so restore it in inline math only.
_INLINE_ONLY = (("\n", "n", "e|eq|abla|otin|ot|u|i|eg"),)


def _restore(text: str, table: tuple[tuple[str, str, str], ...]) -> str:
    for control, letter, tails in table:
        text = re.sub(
            rf"{control}(?=(?:{tails})(?![A-Za-z]))",
            lambda _match, letter=letter: "\\" + letter,
            text,
        )
    return text


def _repair_region(match: re.Match[str]) -> str:
    region = _restore(match.group(), _ALWAYS)
    if region.startswith("$$"):
        return region
    return _restore(region, _INLINE_ONLY)


def restore_latex_escapes(text: str) -> str:
    """Repair commands inside math regions; text outside them is left unchanged."""
    return _MATH.sub(_repair_region, text)


def restore_latex_in_model(value: Any) -> Any:
    """Apply :func:`restore_latex_escapes` to every string of a parsed model."""
    if isinstance(value, str):
        return restore_latex_escapes(value)
    if isinstance(value, list):
        return [restore_latex_in_model(item) for item in value]
    if isinstance(value, dict):
        return {key: restore_latex_in_model(item) for key, item in value.items()}
    if isinstance(value, BaseModel):
        return value.model_copy(
            update={
                name: restore_latex_in_model(getattr(value, name))
                for name in type(value).model_fields
            }
        )
    return value
