"""Deterministic LaTeX cleanup after GPT structure resolve (Math gpt_parser parity)."""

from __future__ import annotations

import re
from collections import Counter

from app.schemas.exam_imports import (
    BlockType,
    DocumentBlock,
    QuestionChoice,
    StructuredQuestion,
)
from app.services.exam_import.formula_decision import (
    all_placeholder_neighbors,
    looks_like_ocr_garbage,
    rewrite_segment_pairs_to_vectors,
    single_plain_letter,
)
from app.services.exam_import.sqrt_repair import repair_empty_roots

_WRAPPED_SINGLE_LETTER = re.compile(
    r"\$\\(?:mathbf|mathrm|mathit|boldsymbol)\{([a-zA-Z])\}\$|\$([a-zA-Z])\$",
    re.IGNORECASE,
)
_BARE_EXPONENT = re.compile(
    r"(?<!\{)(\d+)\^([A-Za-z0-9])\s*([+\-])\s*(-?\d+|[A-Za-z])(?!\})"
)
_LEADING_EQ = re.compile(r"^([A-Za-z]|[A-Za-z]_\{[^}]+\}|[A-Za-z]_\d+)\s*=\s*")
_CHOICE_MATH = re.compile(
    r"^([A-D])\.\s*\$(.+)\$\s*\.?$",
    re.DOTALL,
)
_SCRIPTSTYLE_WRAP = re.compile(r"\\scriptstyle\s*\{([^{}]*)\}")
_BAR_LOWER_VEC = re.compile(
    r"\\(?:bar|overline)\s*\{\s*([a-z](?:_\{[^{}]+\}|_\d+)?)\s*\}"
    r"(?:_\{([^{}]+)\}|_(\d+))?"
)
_OVERLINE_U_OUTSIDE = re.compile(
    r"\\(?:bar|overline)\s*\{\s*([a-z])\s*\}\s*(?:_\{([^{}]+)\}|_(\d+))"
)
_UNCERTAIN_CONFIDENCE = 0.75


def apply_latex_postprocess(
    questions: list[StructuredQuestion],
    blocks: list[DocumentBlock],
) -> list[StructuredQuestion]:
    """Unwrap not_formula letters, fix math LaTeX, normalize MCQ choice vectors."""
    unwrap_pairs = _unwrap_pairs_from_blocks(blocks)

    result: list[StructuredQuestion] = []
    for question in questions:
        stem = _fix_text(question.stem, unwrap_pairs)
        choices = [
            choice.model_copy(
                update={"content": _fix_text(choice.content or "", unwrap_pairs)}
            )
            for choice in question.choices
        ]
        choices = _normalize_mcq_choice_equals(choices)
        choices = _canonicalize_choice_vectors(stem, choices)
        result.append(question.model_copy(update={"stem": stem, "choices": choices}))
    return result


def uncertain_text_from_blocks(
    blocks: list[DocumentBlock],
    *,
    confidence_threshold: float = _UNCERTAIN_CONFIDENCE,
) -> list[dict[str, object]]:
    """TEXT blocks with low Azure confidence (Math uncertain_paragraphs parity)."""
    out: list[dict[str, object]] = []
    for block in blocks:
        if block.block_type != BlockType.TEXT:
            continue
        confidence = None
        for candidate in block.candidates:
            if str(candidate.source).endswith("azure") or candidate.source == "azure":
                confidence = candidate.confidence
                break
        if confidence is None:
            confidence = (block.metadata or {}).get("confidence")
        if confidence is not None and confidence < confidence_threshold:
            preview = (block.text or "")[:200]
            out.append(
                {
                    "block_id": str(block.block_id),
                    "page": block.page_number,
                    "confidence": round(float(confidence), 4),
                    "content_preview": preview,
                }
            )
    return out


def _unwrap_pairs_from_blocks(blocks: list[DocumentBlock]) -> list[tuple[str, str]]:
    """Letter + neighbor pairs for false-positive formula unwrap."""
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for block in blocks:
        if block.block_type != BlockType.FORMULA:
            continue
        meta = block.metadata or {}
        decision = meta.get("formula_decision")
        if decision not in {"not_formula", "needs_llm", "review", None}:
            continue
        letter = _plain_letter_from_block(block)
        if not letter:
            continue
        neighbor = _neighbor_from_block(block)
        key = (letter.lower(), neighbor.lower())
        if key in seen:
            continue
        seen.add(key)
        out.append((letter, neighbor))
    return out


def _plain_letter_from_block(block: DocumentBlock) -> str:
    meta = block.metadata or {}
    chosen = (meta.get("chosen_latex") or "").strip()
    if chosen and len(chosen) == 1:
        return chosen
    for candidate in block.candidates:
        letter = single_plain_letter(candidate.value)
        if letter:
            return letter
    return ""


def _neighbor_from_block(block: DocumentBlock) -> str:
    meta = block.metadata or {}
    for key in ("right_token", "left_token"):
        token = str(meta.get(key) or "").strip()
        if token:
            return token
    nearest = meta.get("nearest_text") or block.text or ""
    for left, right in all_placeholder_neighbors(str(nearest)):
        return right or left
    return ""


def _fix_text(text: str, unwrap_pairs: list[tuple[str, str]]) -> str:
    if not text:
        return text
    fixed = _apply_not_formula_unwrap(text, unwrap_pairs)
    fixed = _fix_math_latex(fixed)
    fixed = repair_empty_roots(fixed) or fixed
    fixed = _BARE_EXPONENT.sub(r"\1^{\2\3\4}", fixed)
    fixed = _strip_scriptstyle_wrappers(fixed)
    fixed = _scrub_garbage_math_spans(fixed)
    try:
        fixed = rewrite_segment_pairs_to_vectors(fixed)
    except Exception:  # noqa: BLE001 — never fail postprocess
        pass
    return fixed


def _fix_math_latex(text: str) -> str:
    if not text:
        return text

    text = re.sub(
        r"(?:→|⟶|⇒|↝)\s*([A-Z]{1,4})\b",
        r"\\overrightarrow{\1}",
        text,
    )
    text = re.sub(
        r"\b([A-Z]{2,4})\s*(?:→|⟶|⇒|↝)",
        r"\\overrightarrow{\1}",
        text,
    )
    text = re.sub(
        r"(?:→|⟶|⇒|↝)\s*([a-z])\b",
        r"\\overset{\\rightarrow}{\1}",
        text,
    )
    text = re.sub(
        r"\b([a-z])\s*(?:→|⟶|⇒|↝)",
        r"\\overset{\\rightarrow}{\1}",
        text,
    )
    text = re.sub(
        r"\b([A-Z]{2,4})[\u20D7\u0305\u0332]+",
        r"\\overrightarrow{\1}",
        text,
    )
    text = re.sub(
        r"\b([a-z])[\u20D7\u0305\u0332]+",
        r"\\overset{\\rightarrow}{\1}",
        text,
    )

    def _fix_math_segment(match: re.Match[str]) -> str:
        seg = match.group(0)
        seg = re.sub(
            r"\\overrightarrow\s+([A-Za-z]{1,4})\b",
            r"\\overrightarrow{\1}",
            seg,
        )
        seg = re.sub(
            r"\\vec\s+([A-Za-z]{1,4})\b",
            r"\\vec{\1}",
            seg,
        )
        seg = re.sub(
            r"\\overrightarrow\{([a-z]+)\}",
            r"\\overset{\\rightarrow}{\1}",
            seg,
        )
        seg = re.sub(
            r"\\vec\{([a-z]+)\}",
            r"\\overset{\\rightarrow}{\1}",
            seg,
        )
        return seg

    text = re.sub(r"\$\$[\s\S]*?\$\$|\$[^$]+\$", _fix_math_segment, text)
    text = re.sub(
        r"\\overrightarrow\{([a-z]+)\}",
        r"\\overset{\\rightarrow}{\1}",
        text,
    )
    text = re.sub(
        r"\\vec\{([a-z]+)\}",
        r"\\overset{\\rightarrow}{\1}",
        text,
    )
    return text


def _unwrap_false_letter(text: str, letter: str) -> str:
    if not text or not letter:
        return text
    esc = re.escape(letter)
    for pat in (
        rf"\$\\mathbf\{{{esc}\}}\$",
        rf"\$\\mathrm\{{{esc}\}}\$",
        rf"\$\\mathit\{{{esc}\}}\$",
        rf"\$\\boldsymbol\{{{esc}\}}\$",
        rf"\${esc}\$",
    ):
        text = re.sub(pat, letter, text, flags=re.IGNORECASE)
    return text


def _apply_not_formula_unwrap(text: str, pairs: list[tuple[str, str]]) -> str:
    for letter, neighbor in pairs:
        if neighbor and neighbor.lower() not in text.lower():
            continue
        text = _unwrap_false_letter(text, letter)
    if pairs:
        plain_letters = {letter.lower() for letter, _ in pairs}
        fixed = text

        def _unwrap(match: re.Match[str]) -> str:
            letter = (match.group(1) or match.group(2) or "").lower()
            if letter in plain_letters:
                return letter
            return match.group(0)

        fixed = _WRAPPED_SINGLE_LETTER.sub(_unwrap, fixed)
        return fixed
    return text


def _canonicalize_choice_vectors(
    content: str,
    choices: list[QuestionChoice],
) -> list[QuestionChoice]:
    if not re.search(r"(?i)vectơ|vector|chỉ\s*phương", content or ""):
        return choices

    def _rew(math: str) -> str:
        def repl_outside(match: re.Match[str]) -> str:
            letter, sub1, sub2 = match.group(1), match.group(2), match.group(3)
            sub = sub1 or sub2
            ident = f"{letter}_{{{sub}}}" if sub else letter
            return r"\overset{\rightarrow}{" + ident + "}"

        def repl_inner(match: re.Match[str]) -> str:
            ident = match.group(1)
            sub = match.group(2) or match.group(3)
            if sub and "_" not in ident:
                ident = f"{ident[0]}_{{{sub}}}"
            return r"\overset{\rightarrow}{" + ident + "}"

        math = _OVERLINE_U_OUTSIDE.sub(repl_outside, math)
        math = _BAR_LOWER_VEC.sub(repl_inner, math)
        math = re.sub(
            r"\\overrightarrow\{([a-z](?:_\{[^{}]+\}|_\d+)?)\}",
            r"\\overset{\\rightarrow}{\1}",
            math,
        )
        return math

    out: list[QuestionChoice] = []
    for choice in choices:
        content_text = choice.content or ""
        updated = re.sub(
            r"\$([^$]+)\$",
            lambda match: "$" + _rew(match.group(1)) + "$",
            content_text,
        )
        out.append(choice.model_copy(update={"content": updated}))
    return out


def _strip_scriptstyle_wrappers(text: str) -> str:
    previous = None
    fixed = text
    while previous != fixed:
        previous = fixed
        fixed = _SCRIPTSTYLE_WRAP.sub(r"\1", fixed)
    return fixed


def _scrub_garbage_math_spans(text: str) -> str:
    def _repl(match: re.Match[str]) -> str:
        inner = match.group(1)
        if looks_like_ocr_garbage(inner) or (
            inner.count("\\scriptstyle") >= 2 and "\\mathrm" in inner
        ):
            return ""
        return match.group(0)

    return re.sub(r"\$([^$]+)\$", _repl, text)


def _normalize_mcq_choice_equals(
    choices: list[QuestionChoice],
) -> list[QuestionChoice]:
    if len(choices) < 2:
        return choices

    parsed: list[tuple[str, str, str | None, str]] = []
    for choice in choices:
        text = (choice.content or "").strip()
        label = (choice.label or "").strip().upper() or (text[:1] if text else "?")
        match = _CHOICE_MATH.match(text)
        if not match:
            math_only = re.match(r"^\$(.+)\$$", text, re.DOTALL)
            if math_only:
                math = math_only.group(1).strip().rstrip(".")
                lead_match = _LEADING_EQ.match(math)
                if lead_match:
                    parsed.append(
                        (label, text, lead_match.group(1), math[lead_match.end() :])
                    )
                else:
                    parsed.append((label, text, None, math))
            else:
                parsed.append((label, text, None, ""))
            continue
        math = match.group(2).strip().rstrip(".")
        lead_match = _LEADING_EQ.match(math)
        if lead_match:
            parsed.append((label, text, lead_match.group(1), math[lead_match.end() :]))
        else:
            parsed.append((label, text, None, math))

    symbols = [item[2] for item in parsed if item[2]]
    if len(symbols) < 2:
        return choices
    sym, count = Counter(symbols).most_common(1)[0]
    if count < 2:
        return choices

    out: list[QuestionChoice] = []
    for choice, (label, _full, lead, rhs) in zip(choices, parsed, strict=True):
        if lead is not None or not rhs:
            out.append(choice)
            continue
        content = f"{label}. ${sym}={rhs}$"
        out.append(choice.model_copy(update={"content": content}))
    return out
