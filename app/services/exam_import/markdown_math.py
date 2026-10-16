"""Normalize Mathpix/LLM math into KaTeX-ready Markdown."""

from __future__ import annotations

import re

_INLINE_PAREN = re.compile(r"\\\((.+?)\\\)", re.DOTALL)
_DISPLAY_BRACKET = re.compile(r"\\\[(.+?)\\\]", re.DOTALL)
_MARKDOWN_IMAGE = re.compile(r"!\[[^\]]*]\(([^)\s]+)(?:\s+['\"][^'\"]*['\"])?\)")
_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif")
_ITEMIZE_ENV = re.compile(r"\\(?:begin|end)\{itemize\}", re.IGNORECASE)
_ITEM_BRACKET = re.compile(r"\\item\[([^\]]*)\]\s*")
_ITEM_BARE = re.compile(r"\\item(?![A-Za-z])\s*")
_ITEM_LETTER = re.compile(r"^\(?([A-Ha-h])\)?\.?$")
_STEM_LIST_LINE = re.compile(r"^(?:(?:[a-h]\)|\([a-h]\))|[-*•])\s", re.IGNORECASE)
_BULLET_INNERS = frozenset({"-", "–", "—", "*", "•"})


def normalize_math_delimiters(text: str) -> str:
    """Convert ``\\(...\\)`` / ``\\[...\\]`` to ``$...$`` / ``$$...$$``."""
    if not text:
        return text
    converted = _DISPLAY_BRACKET.sub(
        lambda match: f"$${match.group(1).strip()}$$", text
    )
    return _INLINE_PAREN.sub(lambda match: f"${match.group(1).strip()}$", converted)


def normalize_math_delimiters_outside_tables(text: str) -> str:
    """Convert TeX delimiters on non-table lines so GFM cells stay untouched."""
    if not text:
        return text
    parts: list[str] = []
    for line in text.splitlines(keepends=True):
        newline = ""
        core = line
        if core.endswith("\r\n"):
            newline = "\r\n"
            core = core[:-2]
        elif core.endswith("\n"):
            newline = "\n"
            core = core[:-1]
        if core.strip().startswith("|"):
            parts.append(core + newline)
        else:
            parts.append(normalize_math_delimiters(core) + newline)
    return "".join(parts)


def wrap_undelimited_formula(text: str) -> str:
    """Wrap a formula block in ``$...$`` when Mathpix omitted delimiters."""
    stripped = text.strip()
    if not stripped:
        return text
    if looks_like_gfm_table(stripped) or "\\begin{tabular}" in stripped:
        return text
    normalized = normalize_math_delimiters(stripped)
    if normalized.startswith("$") or normalized.startswith("$$"):
        return normalized
    return f"${normalized}$"


def markdown_image(filename: str) -> str:
    """Return an inline Markdown image pointing at a figure basename."""
    return f"![]({filename.strip()})"


def first_markdown_image_filename(text: str | None) -> str | None:
    """Return the first Markdown image basename, if any."""
    if not text:
        return None
    match = _MARKDOWN_IMAGE.search(text)
    if not match:
        return None
    return _safe_image_basename(match.group(1))


def _safe_image_basename(raw: str) -> str | None:
    name = raw.strip().replace("\\", "/").rsplit("/", 1)[-1]
    if not name or name in {".", ".."}:
        return None
    lower = name.lower()
    if not lower.endswith(_IMAGE_SUFFIXES):
        return None
    return name


def needs_stem_newline(part: str) -> bool:
    """True when a stem fragment should stay on its own Markdown lines."""
    stripped = part.strip()
    if not stripped:
        return False
    return (
        "\n" in stripped
        or stripped.startswith("|")
        or stripped.startswith("![")
        or stripped.startswith("$$")
        or stripped.startswith("\\begin{tabular}")
        or is_stem_list_line(stripped)
    )


def is_stem_list_line(part: str) -> bool:
    """True for ``a)`` / ``(a)`` statements or markdown bullets in a stem."""
    stripped = part.strip()
    return bool(stripped) and bool(_STEM_LIST_LINE.match(stripped))


def normalize_mathpix_list_markup(text: str) -> str:
    """Turn leftover Mathpix ``\\item[...]`` markup into readable stem lines."""
    if not text:
        return text
    if "\\item" not in text and "itemize" not in text.lower():
        return text
    cleaned = _ITEMIZE_ENV.sub("", text)

    def _replace_item(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        letter = _ITEM_LETTER.match(inner)
        if letter:
            return f"\n{letter.group(1).lower()}) "
        if inner in _BULLET_INNERS:
            return "\n- "
        return "\n- "

    cleaned = _ITEM_BRACKET.sub(_replace_item, cleaned)
    cleaned = _ITEM_BARE.sub("\n- ", cleaned)
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def looks_like_gfm_table(text: str) -> bool:
    """True when ``text`` is already a GitHub-flavored markdown table."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < 2 or not lines[0].startswith("|"):
        return False
    separator = lines[1].replace("|", "").replace(":", "").replace("-", "").strip()
    return separator == ""


def markdown_tables_from_mmd(mmd: str) -> list[str]:
    """Return GFM tables from Mathpix ``result.mmd`` in reading order.

    Cell contents are copied verbatim (SMILES, LaTeX, ``<br>``, text).
    """
    if not mmd:
        return []
    tables: list[str] = []
    lines = mmd.splitlines()
    index = 0
    while index < len(lines):
        current = lines[index].rstrip()
        nxt = lines[index + 1].rstrip() if index + 1 < len(lines) else ""
        if (
            current.lstrip().startswith("|")
            and nxt.lstrip().startswith("|")
            and looks_like_gfm_table(f"{current}\n{nxt}")
        ):
            chunk = [current.strip(), nxt.strip()]
            index += 2
            while index < len(lines) and lines[index].lstrip().startswith("|"):
                chunk.append(lines[index].strip())
                index += 1
            tables.append("\n".join(chunk))
            continue
        index += 1
    return tables


_TABULAR_ENV = re.compile(r"\\begin\{tabular\}.*?\\end\{tabular\}", re.DOTALL)


def contains_latex_tabular(text: str | None) -> bool:
    """True when layout text still carries a LaTeX tabular environment."""
    return text is not None and "\\begin{tabular}" in text


def splice_mmd_tables_into_text(
    text: str,
    tables: list[str],
    start: int = 0,
) -> tuple[str, int]:
    """Replace LaTeX ``tabular`` environments with GFM from ``result.mmd``.

    Cell contents are not parsed. Remaining ``tabular`` is left untouched when
    ``.mmd`` has no matching table.
    """
    if not text or not contains_latex_tabular(text):
        return text, start
    index = start

    def _replace(_match: re.Match[str]) -> str:
        nonlocal index
        if index >= len(tables):
            return _match.group(0)
        table = tables[index]
        index += 1
        return f"\n\n{table}\n\n"

    return _TABULAR_ENV.sub(_replace, text), index
