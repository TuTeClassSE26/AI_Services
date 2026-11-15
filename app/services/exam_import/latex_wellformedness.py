"""Mathpix-aware LaTeX well-formedness checks for exam import review issues.

OCR often embeds layout environments (itemize/tabular), markdown images, and
optional-arg commands like ``\\item[a)]``. Naive brace/paren scanners flag those
as invalid LaTeX even when the math itself is fine. These helpers strip layout
noise and only enforce pairing for math-relevant constructs.
"""

from __future__ import annotations

import re

# Layout envs Mathpix commonly emits for MCQ options / tables — not math structure.
_LAYOUT_ENVS = frozenset(
    {
        "itemize",
        "enumerate",
        "description",
        "tabular",
        "tabular*",
        "center",
        "flushleft",
        "flushright",
        "minipage",
        "figure",
        "table",
        "quote",
        "quotation",
    }
)

# Environments where unpaired \\begin/\\end still matters for formula correctness.
_MATH_ENVS = frozenset(
    {
        "cases",
        "matrix",
        "pmatrix",
        "bmatrix",
        "vmatrix",
        "Vmatrix",
        "aligned",
        "align",
        "align*",
        "array",
        "gather",
        "gather*",
        "equation",
        "equation*",
        "split",
    }
)

_ENV_PATTERN = re.compile(r"\\(begin|end)\{([a-zA-Z0-9*]+)\}")
_MARKDOWN_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LAYOUT_FRAGMENT = re.compile(
    r"^\s*(\\begin\{(?:itemize|enumerate|tabular\*?)\}|\\end\{(?:itemize|enumerate|tabular\*?)\}|"
    r"\\item(?:\[[^\]]*\])?)\s*$",
    re.IGNORECASE,
)


def strip_mathpix_noise(text: str) -> str:
    """Remove markdown images and neutralize layout environments before scanning."""
    cleaned = _MARKDOWN_IMAGE.sub(" ", text or "")
    # Drop optional args on \\item / \\begin so ``\\item[a)]`` does not break ``[]`` pairing.
    cleaned = re.sub(r"\\item\[[^\]]*\]", r"\\item ", cleaned)
    cleaned = re.sub(
        r"\\begin\{([a-zA-Z0-9*]+)\}(?:\[[^\]]*\])*",
        lambda match: (
            " " if match.group(1) in _LAYOUT_ENVS else f"\\begin{{{match.group(1)}}}"
        ),
        cleaned,
    )
    cleaned = re.sub(
        r"\\end\{([a-zA-Z0-9*]+)\}",
        lambda match: " " if match.group(1) in _LAYOUT_ENVS else match.group(0),
        cleaned,
    )
    return cleaned


def is_layout_only_fragment(text: str) -> bool:
    """True for OCR shards that are only list/table markers (common Mathpix splits)."""
    stripped = (text or "").strip()
    if not stripped:
        return True
    if _LAYOUT_FRAGMENT.match(stripped):
        return True
    # Short shards that are almost entirely layout commands.
    without_layout = strip_mathpix_noise(stripped).strip()
    if not without_layout:
        return True
    if (
        len(stripped) < 80
        and stripped.count("\\item") >= 1
        and "$" not in without_layout
    ):
        # Keep checking if remaining text still has unmatched math braces.
        return "{" not in without_layout and "}" not in without_layout
    return False


def is_latex_well_formed(text: str) -> bool:
    """Return True when math-relevant delimiters look balanced after Mathpix cleanup.

    - Ignores ``()`` (Vietnamese prose / score headers).
    - Ignores ``[]`` (half-open intervals such as ``[0;1)`` and ``(0;1]``).
    - Ignores layout envs (itemize, tabular, …).
    - Still flags real math issues: unclosed ``{``, odd ``$``, unpaired math envs.
    """
    if not (text or "").strip():
        return True
    if is_layout_only_fragment(text):
        return True

    cleaned = strip_mathpix_noise(text)

    env_stack: list[str] = []
    for match in _ENV_PATTERN.finditer(cleaned):
        tag_type, env_name = match.groups()
        if env_name in _LAYOUT_ENVS:
            continue
        if env_name not in _MATH_ENVS:
            # Unknown env: do not hard-fail (Mathpix invents wrappers).
            continue
        if tag_type == "begin":
            env_stack.append(env_name)
        elif not env_stack or env_stack.pop() != env_name:
            return False
    if env_stack:
        return False

    stack: list[str] = []
    # Square brackets are interval notation in Vietnamese exams, not required pairs.
    pairs = {"{": "}"}
    in_escape = False
    dollar_count = 0
    i = 0
    length = len(cleaned)
    while i < length:
        char = cleaned[i]
        if in_escape:
            in_escape = False
            i += 1
            continue
        if char == "\\":
            in_escape = True
            i += 1
            continue
        if char == "$":
            dollar_count += 1
            i += 1
            continue
        if char in pairs:
            stack.append(char)
            i += 1
            continue
        if char in pairs.values():
            if not stack:
                return False
            top = stack.pop()
            if pairs[top] != char:
                return False
            i += 1
            continue
        i += 1

    return not stack and (dollar_count % 2 == 0)
