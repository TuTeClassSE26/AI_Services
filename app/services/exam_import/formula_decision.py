"""Decide lock / needs_llm / review / not_formula for formula DocumentBlocks.

Slim port of Math formula_resolve ideas: confidence matrix, Vietnamese
false-positive letters, MCQ label strip. Annotates block.metadata only.
"""

from __future__ import annotations

import logging
import re
from difflib import SequenceMatcher

from app.core.config import get_settings
from app.schemas.exam_imports import (
    BlockType,
    Candidate,
    CandidateSource,
    DocumentBlock,
)

logger = logging.getLogger(__name__)

_PIX2TEX_DEFAULT_CONF = 0.6
_PLACEHOLDER_RE = re.compile(r":formula\d*:|\[formula\]", re.IGNORECASE)
_VIET_CHAR = re.compile(
    r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]",
    re.IGNORECASE,
)
_MATH_NEIGHBOR = re.compile(r"^[=+\-*/()\[\]{}<>≤≥±.,;:]$|^\d")
_MATH_EXPR_HINT = re.compile(
    r"[=^_]|\\(?:frac|sqrt|sum|int|tan|sin|cos|cot|log|ln|left|right|"
    r"overline|underline|vec|overrightarrow|bar|cdot|times|pm|mp|in|"
    r"mathbb|mathcal)|"
    r"\d|!",
    re.IGNORECASE,
)
_STRICT_LETTER = re.compile(
    r"^(?:"
    r"\\(?:mathbf|mathrm|mathit|mathsf|textrm|textbf|boldsymbol|mathcal|cal)"
    r"\s*\{?\s*([a-z])\s*\}?"
    r"|([a-z])"
    r")$"
)
_OPTION_LABEL = re.compile(r"(?:^|[\s,;:])([A-D])\s*[\.\)]", re.IGNORECASE)
_CHOICE_PREFIXES = [
    re.compile(
        r"^\\(?:mathbf|mathrm|mathit|boldsymbol|textbf)\{([A-Da-d])\}(?:=|:)?",
    ),
    re.compile(r"^([A-Da-d])_\{0\}"),
    re.compile(r"^([A-Da-d])_0"),
    re.compile(r"^([A-Da-d])(?:[\.\)=:])"),
]
_PLACEHOLDER_VALUES = frozenset({"", "[formula]", ":formula:"})
_INVALID_LATEX = re.compile(
    r"\\v(?![a-zA-Z])|\\mathrm\{\\v\}|\\hat\{\\mathbf\{0\}\}|\\hat\{Q\}"
)
_OCR_GARBAGE_MATHRM = re.compile(
    r"\\mathrm\s*\{([a-z]{4,})\}",
    re.IGNORECASE,
)
_KNOWN_MATHRM_WORDS = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "cot",
        "log",
        "ln",
        "lim",
        "max",
        "min",
        "sup",
        "inf",
        "det",
        "dim",
        "ker",
        "hom",
        "gcd",
        "lcm",
        "mod",
        "arg",
        "deg",
        "exp",
        "abs",
        "tr",
        "diag",
    }
)
_SEGMENT_HINTS = re.compile(
    r"(?i)đoạn\s*thẳng|độ\s*dài|cạnh\s+|đường\s*cao|trung\s*tuyến|"
    r"trung\s*điểm|chu\s*vi|diện\s*tích\s*tam\s*giác"
)
_VECTOR_HINTS = re.compile(
    r"(?i)vectơ|vector|vectơ\s*chỉ\s*phương|tổng\s*vectơ|"
    r"tứ\s*diện|trọng\s*tâm|vuông\s*góc|pháp\s*tuyến"
)
_SEGMENT_CMDS = frozenset({"overline", "bar", "underline"})
_VECTOR_CMDS = frozenset({"overrightarrow", "overleftarrow", "vec"})
_ACCENT_CMD = re.compile(
    r"\\(overline|bar|underline|overrightarrow|overleftarrow|vec)(?![a-zA-Z])"
)
_UPPER_PAIR = re.compile(r"^[A-Z]{2,4}$")
_LOWER_VEC_IDENT = re.compile(r"^[a-z](?:_\{[^{}]+\}|_\d+)?$")
_POINTISH = re.compile(
    r"(?:\\(?:mathrm|mathbf|mathit|boldsymbol)\{)?([A-Za-z])\}?" r"(?:\\left)?\("
)
_LEADING_LETTER = re.compile(
    r"^(?:\\scriptstyle)?"
    r"(?:\\(?:mathrm|mathbf|mathit|boldsymbol|mathcal)\{)?"
    r"([A-Za-z])"
)


def normalize_latex(raw: str | None) -> str:
    """Strip delimiters / whitespace for comparison only."""
    if not raw:
        return ""
    text = raw.strip()
    if text.startswith("$$") and text.endswith("$$"):
        text = text[2:-2].strip()
    elif text.startswith("$") and text.endswith("$"):
        text = text[1:-1].strip()
    text = re.sub(r"\s+", "", text)
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"\^\{([^{}]+)\}", r"^\1", text)
        text = re.sub(r"_\{([^{}]+)\}", r"_\1", text)
        text = re.sub(r"\{([^{}]+)\}", r"\1", text)
    return text


def similarity_ratio(a: str, b: str) -> float:
    """Measure normalized text similarity between formula candidates."""
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def looks_like_math_expression(latex: str | None) -> bool:
    """Identify text with the structure of a math expression."""
    if not latex or not latex.strip():
        return False
    raw = latex.strip().strip("$")
    if _MATH_EXPR_HINT.search(raw):
        return True
    if re.search(r"\([A-Za-z]\)|\\left\s*\(\s*[A-Za-z]\s*\\right\s*\)", raw):
        return True
    compact = re.sub(r"\\[a-zA-Z]+", " ", raw)
    letters = re.findall(r"[A-Za-z]", compact)
    return len(letters) >= 2


def has_invalid_latex(latex: str | None) -> bool:
    """Detect malformed LaTeX in a formula candidate."""
    if not latex:
        return False
    if _INVALID_LATEX.search(latex):
        return True
    return looks_like_ocr_garbage(latex)


def looks_like_ocr_garbage(latex: str | None) -> bool:
    """Detect nested scriptstyle / nonsense \\mathrm words from bad Pix2Tex crops."""
    if not latex:
        return False
    raw = latex.strip().strip("$")
    if raw.count("\\scriptstyle") >= 2:
        return True
    nonsense = 0
    for match in _OCR_GARBAGE_MATHRM.finditer(raw):
        word = match.group(1).casefold()
        if word not in _KNOWN_MATHRM_WORDS:
            nonsense += 1
    if nonsense >= 2:
        return True
    # Classic Pix dump: many nested mathrm + scriptstyle frac
    if nonsense >= 1 and "\\scriptstyle" in raw and "\\frac" in raw:
        return True
    return False


def math_structure_conflict(azure_latex: str | None, pix_latex: str | None) -> bool:
    """Detect incompatible mathematical structure between candidates."""
    a = normalize_latex(azure_latex)
    b = normalize_latex(pix_latex)
    if not a or not b:
        return False
    if ("!" in a) != ("!" in b):
        return True
    da, db = set(re.findall(r"\d+", a)), set(re.findall(r"\d+", b))
    if da != db and (da or db):
        return True
    if ("|" in a) != ("|" in b):
        return True
    if ("\\perp" in a or "perp" in a) != ("\\perp" in b or "perp" in b):
        # SA\\perp SB vs SALSB
        if re.search(r"[A-Z]{3,}", b) and "\\perp" in (azure_latex or ""):
            return True
        if re.search(r"[A-Z]{3,}", a) and "\\perp" in (pix_latex or ""):
            return True
    return False


def _extract_braced(text: str, start: int) -> tuple[str | None, int]:
    if start >= len(text) or text[start] != "{":
        return None, start
    depth = 0
    for i, ch in enumerate(text[start:], start):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1 : i], i + 1
    return None, start


def _cmd_argument(text: str, after_cmd: int) -> tuple[str | None, int]:
    j = after_cmd
    while j < len(text) and text[j].isspace():
        j += 1
    if j < len(text) and text[j] == "{":
        inner, end = _extract_braced(text, j)
        if inner is None:
            return None, after_cmd
        return inner.strip(), end
    return None, after_cmd


def extract_accent_pairs(latex: str | None) -> list[tuple[str, str, str]]:
    """Find letter pairs carrying vector or segment accents."""
    if not latex:
        return []
    found: list[tuple[str, str, str]] = []
    for match in _ACCENT_CMD.finditer(latex):
        arg, _end = _cmd_argument(latex, match.end())
        if not arg or not _UPPER_PAIR.match(arg):
            continue
        cmd = match.group(1)
        family = "segment" if cmd in _SEGMENT_CMDS else "vector"
        found.append((family, cmd, arg))
    for match in re.finditer(r"\\overset\{\\rightarrow\}\{([^{}]+)\}", latex):
        ident = match.group(1).strip()
        if _UPPER_PAIR.match(ident):
            found.append(("vector", "overset_rightarrow", ident))
    return found


def uses_segment_on_pairs(latex: str | None) -> bool:
    """Check whether named pairs use segment notation."""
    return any(fam == "segment" for fam, _cmd, _ident in extract_accent_pairs(latex))


def uses_lower_segment_vector(latex: str | None) -> bool:
    """Check whether lowercase segment vectors appear."""
    if not latex:
        return False
    for match in re.finditer(r"\\(overline|bar)(?![a-zA-Z])", latex):
        arg, end = _cmd_argument(latex, match.end())
        if arg and _LOWER_VEC_IDENT.match(arg):
            return True
        if (
            arg
            and re.fullmatch(r"[a-z]", arg)
            and re.match(r"_\{[^{}]+\}|_\d+", latex[end:])
        ):
            return True
    return False


def geometry_semantic_hint(paragraph: str | None, latex: str | None) -> str:
    """Identify geometric context for formula interpretation."""
    para = paragraph or ""
    if _SEGMENT_HINTS.search(para):
        return "segment"
    if _VECTOR_HINTS.search(para):
        return "vector"
    compact = re.sub(r"\\[a-zA-Z]+", "", normalize_latex(latex))
    compact = re.sub(r"[{}]", "", compact)
    pairs = re.findall(r"[A-Z]{2}", compact)
    if len(set(pairs)) >= 3 and "+" in compact:
        return "vector"
    return "unknown"


def has_semantic_ambiguity(
    azure_latex: str | None,
    pix_latex: str | None,
    hint: str,
) -> bool:
    """Detect ambiguous segment and vector notation."""
    fa = {fam for fam, _c, _i in extract_accent_pairs(azure_latex)}
    fp = {fam for fam, _c, _i in extract_accent_pairs(pix_latex)}
    used = fa | fp
    if fa and fp and fa != fp:
        return True
    if hint == "vector" and "segment" in used:
        return True
    return False


def rewrite_segment_pairs_to_vectors(latex: str) -> str:
    """Rewrite geometric segment pairs as vectors when supported."""
    out: list[str] = []
    i = 0
    while i < len(latex):
        match = re.search(r"\\(overline|bar)(?![a-zA-Z])", latex[i:])
        if not match:
            out.append(latex[i:])
            break
        abs_start = i + match.start()
        out.append(latex[i:abs_start])
        after_cmd = i + match.end()
        arg, end = _cmd_argument(latex, after_cmd)
        if arg and _UPPER_PAIR.match(arg):
            out.append(r"\overrightarrow{" + arg + "}")
            i = end
        elif arg and _LOWER_VEC_IDENT.match(arg):
            out.append(r"\overset{\rightarrow}{" + arg + "}")
            i = end
        else:
            out.append(match.group(0))
            i = after_cmd
    return "".join(out)


def best_vector_rewrite(azure_latex: str | None, pix_latex: str | None) -> str | None:
    """Choose the strongest vector notation rewrite."""
    for candidate in (azure_latex, pix_latex):
        if not candidate:
            continue
        rewritten = rewrite_segment_pairs_to_vectors(candidate)
        rewritten = re.sub(
            r"\\overrightarrow\{([a-z](?:_\{[^{}]+\}|_\d+)?)\}",
            r"\\overset{\\rightarrow}{\1}",
            rewritten,
        )
        if rewritten != candidate:
            return rewritten
    return None


def leading_math_letter(latex: str | None) -> str | None:
    """Extract the first mathematical letter from text."""
    if not latex:
        return None
    compact = re.sub(r"\s+", "", latex.strip().strip("$"))
    compact = re.sub(r"^\\scriptstyle", "", compact)
    match = _LEADING_LETTER.match(compact)
    return match.group(1) if match else None


def looks_like_named_point(latex: str | None) -> bool:
    """Identify notation that names a geometric point."""
    if not latex:
        return False
    compact = re.sub(r"\s+", "", latex.strip().strip("$"))
    compact = re.sub(r"^\\scriptstyle", "", compact)
    return bool(_POINTISH.search(compact))


def _digit_point_label(latex: str | None) -> bool:
    """Azure sometimes reads I(1;1) as 1(1;1)."""
    if not latex:
        return False
    compact = re.sub(r"\s+", "", latex.strip().strip("$"))
    compact = re.sub(r"^\\scriptstyle", "", compact)
    return bool(re.match(r"\d+(?:\\left)?\(", compact))


def identity_conflict(azure_latex: str | None, pix_latex: str | None) -> bool:
    """True when OCR disagree on identity-critical tokens."""
    a = normalize_latex(azure_latex)
    b = normalize_latex(pix_latex)
    if not a or not b:
        return False
    la, lb = leading_math_letter(azure_latex), leading_math_letter(pix_latex)
    if (
        la
        and lb
        and la.lower() != lb.lower()
        and (looks_like_named_point(azure_latex) or looks_like_named_point(pix_latex))
    ):
        return True
    if _digit_point_label(azure_latex) and looks_like_named_point(pix_latex):
        return True
    if _digit_point_label(pix_latex) and looks_like_named_point(azure_latex):
        return True
    if "mathbb{N}" in a and "mathbb{N}" in b and ("*" in a) != ("*" in b):
        return True
    ma = re.search(r"([a-zA-Z])=([0-9A-Za-z])", a)
    mb = re.search(r"([a-zA-Z])=([0-9A-Za-z])", b)
    if ma and mb and ma.group(1).lower() == mb.group(1).lower():
        va, vb = ma.group(2), mb.group(2)
        if va != vb and (va.isdigit() != vb.isdigit() or va.lower() != vb.lower()):
            return True
    return False


def prefer_azure_on_identity(
    azure_latex: str | None,
    pix_latex: str | None,
) -> bool:
    """Prefer Azure when it has a clearer point/set label than Pix2Tex."""
    if not azure_latex:
        return False
    if has_invalid_latex(pix_latex) and not has_invalid_latex(azure_latex):
        return True
    la, lb = leading_math_letter(azure_latex), leading_math_letter(pix_latex)
    if looks_like_named_point(azure_latex) and la and la.isupper():
        if not lb or lb.lower() != la.lower():
            return True
    if _digit_point_label(azure_latex) and looks_like_named_point(pix_latex):
        return True
    na, nb = normalize_latex(azure_latex), normalize_latex(pix_latex)
    if "*" in na and "*" not in nb and "mathbb{N}" in na:
        return True
    ma = re.search(r"([a-zA-Z])=(\d)", na)
    mb = re.search(r"([a-zA-Z])=([A-Za-z])", nb)
    if ma and mb and ma.group(1).lower() == mb.group(1).lower():
        return True
    return False


def single_plain_letter(latex: str | None) -> str | None:
    """Return a lone unaccented letter when present."""
    if not latex or looks_like_math_expression(latex):
        return None
    text = re.sub(r"\s+", "", latex.strip().strip("$"))
    match = _STRICT_LETTER.fullmatch(text)
    if not match:
        return None
    return (match.group(1) or match.group(2) or "").lower() or None


def _is_viet_token(tok: str) -> bool:
    tok = re.sub(r"^[^\w]+|[^\w]+$", "", tok or "", flags=re.UNICODE)
    return bool(tok) and bool(_VIET_CHAR.search(tok))


def _looks_math_token(tok: str) -> bool:
    tok = (tok or "").strip()
    return bool(tok) and bool(_MATH_NEIGHBOR.match(tok))


def all_placeholder_neighbors(paragraph: str | None) -> list[tuple[str, str]]:
    """Find all neighboring formula placeholder tokens."""
    para = paragraph or ""
    out: list[tuple[str, str]] = []
    for match in _PLACEHOLDER_RE.finditer(para):
        left_parts = para[: match.start()].strip().split()
        right_parts = para[match.end() :].strip().split()
        out.append(
            (
                left_parts[-1] if left_parts else "",
                right_parts[0] if right_parts else "",
            )
        )
    return out


def false_positive_letter(
    azure_latex: str | None,
    pix_latex: str | None,
    nearest_paragraph: str | None,
) -> str | None:
    """Lone lowercase letter inside Vietnamese prose (e.g. y in 'y tế')."""
    if looks_like_math_expression(azure_latex) or looks_like_math_expression(pix_latex):
        return None
    letter = single_plain_letter(azure_latex) or single_plain_letter(pix_latex)
    if not letter:
        return None
    for raw in (azure_latex, pix_latex):
        if not raw:
            continue
        if re.search(r"[A-Z]", raw) and not re.search(r"[a-z]", raw):
            return None
    for left, right in all_placeholder_neighbors(nearest_paragraph):
        if _looks_math_token(left) or _looks_math_token(right):
            continue
        if _is_viet_token(left) and _is_viet_token(right):
            return letter
        if _is_viet_token(left) and right.lower() == letter:
            return letter
        if left.lower() == letter and _is_viet_token(right):
            return letter
    return None


def mcq_option_context(paragraph: str | None) -> bool:
    """Identify whether text belongs to a multiple choice option."""
    para = paragraph or ""
    labels = {m.group(1).upper() for m in _OPTION_LABEL.finditer(" " + para)}
    if len(labels) >= 2:
        return True
    return bool(re.search(r"[A-D]\s*[\.\)]\s*:formula:", para, re.IGNORECASE))


def strip_leading_choice_label(latex: str | None) -> tuple[str | None, str]:
    """Remove a leading multiple choice option label."""
    raw = (latex or "").strip()
    if not raw:
        return None, ""
    compact = re.sub(r"\s+", "", raw).strip("$")
    for pat in _CHOICE_PREFIXES:
        match = pat.match(compact)
        if match:
            return match.group(1).upper(), compact[match.end() :]
    return None, compact


def is_simple_choice_value(rest: str) -> bool:
    """Check whether an option contains a simple answer value."""
    text = (rest or "").strip().strip("$")
    if not text or len(text) > 48:
        return False
    # Long named identities (AG=…) are real math, not MCQ label crops.
    if re.search(r"[A-Z]{2,}", text) and "=" in text:
        return False
    return True


def apply_mcq_label_strip(
    azure_latex: str | None,
    pix_latex: str | None,
    nearest_paragraph: str | None,
) -> dict[str, str] | None:
    """Remove option labels from parsed multiple choice values."""
    if not mcq_option_context(nearest_paragraph):
        return None
    a_lab, a_rest = strip_leading_choice_label(azure_latex)
    p_lab, p_rest = strip_leading_choice_label(pix_latex)
    a_ok = bool(a_lab and is_simple_choice_value(a_rest))
    p_ok = bool(p_lab and is_simple_choice_value(p_rest))
    if not a_ok and not p_ok:
        return None
    chosen = a_rest if a_ok else p_rest
    source = "azure" if a_ok else "pix2tex"
    if a_ok and p_ok:
        if normalize_latex(a_rest) == normalize_latex(p_rest):
            chosen, source = a_rest, "azure"
        elif a_rest.startswith("-") and not p_rest.startswith("-"):
            chosen, source = a_rest, "azure"
        elif p_rest.startswith("-") and not a_rest.startswith("-"):
            chosen, source = p_rest, "pix2tex"
    label = (a_lab or p_lab or "").upper()
    return {
        "label": label,
        "chosen": chosen.strip().strip("$"),
        "source": source,
    }


def _is_placeholder(value: str | None) -> bool:
    return (value or "").strip().casefold() in _PLACEHOLDER_VALUES


def _candidate_by_source(
    block: DocumentBlock,
    source: CandidateSource,
) -> Candidate | None:
    for candidate in block.candidates:
        cand_source = candidate.source
        if isinstance(cand_source, str):
            try:
                cand_source = CandidateSource(cand_source)
            except ValueError:
                continue
        if cand_source == source:
            return candidate
    return None


def nearest_text_for_block(
    block: DocumentBlock,
    blocks: list[DocumentBlock],
) -> str:
    """Closest same-page TEXT blocks (reading order) as paragraph context."""
    same_page = [
        b
        for b in blocks
        if b.page_number == block.page_number and b.block_type == BlockType.TEXT
    ]
    if not same_page:
        return ""
    try:
        index = next(i for i, b in enumerate(blocks) if b.block_id == block.block_id)
    except StopIteration:
        index = 0
    before = [
        b
        for b in blocks[:index]
        if b.page_number == block.page_number and b.block_type == BlockType.TEXT
    ]
    after = [
        b
        for b in blocks[index + 1 :]
        if b.page_number == block.page_number and b.block_type == BlockType.TEXT
    ]
    parts: list[str] = []
    if before:
        parts.append((before[-1].text or "").strip())
    if after:
        parts.append((after[0].text or "").strip())
    if not parts and same_page:
        parts.append((same_page[0].text or "").strip())
    return " ".join(p for p in parts if p)


def _conf(candidate: Candidate | None, *, default: float | None = None) -> float | None:
    if candidate is None:
        return default
    if candidate.confidence is not None:
        return candidate.confidence
    return default


def resolve_formula_block(
    block: DocumentBlock,
    *,
    nearest_text: str,
    conf_high: float,
    conf_low: float,
    similar_th: float,
) -> dict[str, str]:
    """Return metadata fields for one FORMULA block."""
    omml = _candidate_by_source(block, CandidateSource.OMML)
    azure = _candidate_by_source(block, CandidateSource.AZURE)
    pix = _candidate_by_source(block, CandidateSource.PIX2TEX)

    if omml and omml.value and not _is_placeholder(omml.value):
        return {
            "formula_decision": "lock",
            "chosen_latex": omml.value,
            "chosen_source": "omml",
            "formula_reason": "omml_present",
        }

    azure_val = None if azure is None or _is_placeholder(azure.value) else azure.value
    pix_val = None if pix is None or _is_placeholder(pix.value) else pix.value
    ac = _conf(azure)
    pc = _conf(pix, default=_PIX2TEX_DEFAULT_CONF if pix_val else None)

    fp = false_positive_letter(azure_val, pix_val, nearest_text)
    if fp:
        return {
            "formula_decision": "not_formula",
            "chosen_latex": fp,
            "chosen_source": "none",
            "formula_reason": f"false_positive_letter={fp}",
        }

    stripped = apply_mcq_label_strip(azure_val, pix_val, nearest_text)
    if stripped and stripped["chosen"]:
        return {
            "formula_decision": "lock",
            "chosen_latex": stripped["chosen"],
            "chosen_source": stripped["source"],
            "formula_reason": f"mcq_label_strip label={stripped['label']}",
        }

    na = normalize_latex(azure_val)
    np_ = normalize_latex(pix_val)
    has_azure = bool(na)
    has_pix = bool(np_)

    if not has_azure and not has_pix:
        return {
            "formula_decision": "review",
            "chosen_latex": "",
            "chosen_source": "none",
            "formula_reason": "both_sources_empty",
        }

    if has_azure and not has_pix:
        return _single_source_decision(
            azure_val or "",
            ac,
            "azure",
            conf_high=conf_high,
            conf_low=conf_low,
        )
    if has_pix and not has_azure:
        return _single_source_decision(
            pix_val or "",
            pc,
            "pix2tex",
            conf_high=conf_high,
            conf_low=conf_low,
        )

    assert azure_val is not None and pix_val is not None
    sim = similarity_ratio(na, np_)

    azure_bad = has_invalid_latex(azure_val)
    pix_bad = has_invalid_latex(pix_val)
    if azure_bad and not pix_bad:
        return {
            "formula_decision": "lock" if (pc or 0.0) >= conf_high else "needs_llm",
            "chosen_latex": pix_val if (pc or 0.0) >= conf_high else "",
            "chosen_source": "pix2tex" if (pc or 0.0) >= conf_high else "none",
            "formula_reason": "azure_invalid_latex",
        }
    if pix_bad and not azure_bad:
        return {
            "formula_decision": "lock" if (ac or 0.0) >= conf_high else "needs_llm",
            "chosen_latex": azure_val if (ac or 0.0) >= conf_high else "",
            "chosen_source": "azure" if (ac or 0.0) >= conf_high else "none",
            "formula_reason": "pix_invalid_or_garbage",
        }
    if azure_bad and pix_bad:
        return {
            "formula_decision": "review",
            "chosen_latex": "",
            "chosen_source": "none",
            "formula_reason": "both_invalid_latex",
        }

    semantic_hint = geometry_semantic_hint(nearest_text, pix_val or azure_val)
    semantic_ambiguity = has_semantic_ambiguity(azure_val, pix_val, semantic_hint)
    suggested = (
        best_vector_rewrite(azure_val, pix_val) if semantic_hint == "vector" else None
    )
    lower_vec = uses_lower_segment_vector(azure_val) or uses_lower_segment_vector(
        pix_val
    )
    if (
        suggested
        and semantic_hint == "vector"
        and (
            semantic_ambiguity
            or uses_segment_on_pairs(azure_val)
            or uses_segment_on_pairs(pix_val)
            or lower_vec
        )
    ):
        return {
            "formula_decision": "lock",
            "chosen_latex": suggested,
            "chosen_source": "semantic",
            "formula_reason": f"semantic_vector hint={semantic_hint}",
            "semantic_hint": semantic_hint,
            "suggested_latex": suggested,
        }
    if semantic_ambiguity:
        return {
            "formula_decision": "needs_llm",
            "chosen_latex": suggested or "",
            "chosen_source": "semantic" if suggested else "none",
            "formula_reason": f"semantic_ambiguity hint={semantic_hint}",
            "semantic_hint": semantic_hint,
            "suggested_latex": suggested or "",
        }

    if identity_conflict(azure_val, pix_val) or math_structure_conflict(
        azure_val, pix_val
    ):
        kind = (
            "identity_conflict"
            if identity_conflict(azure_val, pix_val)
            else "math_structure_conflict"
        )
        if prefer_azure_on_identity(azure_val, pix_val):
            return {
                "formula_decision": "needs_llm",
                "chosen_latex": azure_val,
                "chosen_source": "azure",
                "formula_reason": f"{kind} prefer_azure sim={sim:.2f}",
                "semantic_hint": semantic_hint,
            }
        return {
            "formula_decision": "needs_llm",
            "chosen_latex": "",
            "chosen_source": "none",
            "formula_reason": f"{kind} sim={sim:.2f}",
            "semantic_hint": semantic_hint,
        }

    if sim >= similar_th:
        pick_azure = (ac or 0.0) >= (pc or 0.0)
        chosen = azure_val if pick_azure else pix_val
        source = "azure" if pick_azure else "pix2tex"
        if looks_like_ocr_garbage(chosen):
            return {
                "formula_decision": "needs_llm",
                "chosen_latex": (
                    azure_val if not looks_like_ocr_garbage(azure_val) else ""
                ),
                "chosen_source": (
                    "azure" if not looks_like_ocr_garbage(azure_val) else "none"
                ),
                "formula_reason": f"similar_but_garbage sim={sim:.2f}",
            }
        return {
            "formula_decision": "lock",
            "chosen_latex": chosen,
            "chosen_source": source,
            "formula_reason": f"similar={sim:.2f}; pick higher conf",
        }

    ac_v = ac if ac is not None else 0.0
    pc_v = pc if pc is not None else 0.0
    if ac_v >= conf_high and pc_v < conf_low:
        return {
            "formula_decision": "lock",
            "chosen_latex": azure_val,
            "chosen_source": "azure",
            "formula_reason": f"azure_high={ac_v:.2f} pix_low={pc_v:.2f}",
        }
    if pc_v >= conf_high and ac_v < conf_low:
        if looks_like_ocr_garbage(pix_val):
            return {
                "formula_decision": "needs_llm",
                "chosen_latex": azure_val,
                "chosen_source": "azure",
                "formula_reason": "pix_high_but_garbage prefer_azure",
            }
        return {
            "formula_decision": "lock",
            "chosen_latex": pix_val,
            "chosen_source": "pix2tex",
            "formula_reason": f"pix_high={pc_v:.2f} azure_low={ac_v:.2f}",
        }

    return {
        "formula_decision": "needs_llm",
        "chosen_latex": "",
        "chosen_source": "none",
        "formula_reason": f"conflict sim={sim:.2f}",
        "semantic_hint": semantic_hint,
        "suggested_latex": suggested or "",
    }


def _single_source_decision(
    latex: str,
    conf: float | None,
    source: str,
    *,
    conf_high: float,
    conf_low: float,
) -> dict[str, str]:
    if looks_like_ocr_garbage(latex):
        return {
            "formula_decision": "review",
            "chosen_latex": "",
            "chosen_source": "none",
            "formula_reason": f"single {source} ocr_garbage",
        }
    c = conf if conf is not None else 0.0
    if c >= conf_high:
        decision = "lock"
        reason = f"single {source} conf={c:.2f} >= HIGH"
        chosen = latex
        chosen_source = source
    elif c >= conf_low:
        decision = "needs_llm"
        reason = f"single {source} conf={c:.2f} mid"
        chosen = latex
        chosen_source = source
    else:
        decision = "review"
        reason = f"single {source} conf={c:.2f} < LOW"
        chosen = ""
        chosen_source = "none"
    return {
        "formula_decision": decision,
        "chosen_latex": chosen,
        "chosen_source": chosen_source,
        "formula_reason": reason,
    }


def annotate_formula_decisions(blocks: list[DocumentBlock]) -> list[DocumentBlock]:
    """Annotate FORMULA blocks with decision metadata; return same list."""
    settings = get_settings()
    conf_high = settings.exam_import_formula_conf_high
    conf_low = settings.exam_import_formula_conf_low
    similar_th = settings.exam_import_formula_similar

    locked = needs_llm = review = not_formula = 0
    for block in blocks:
        if block.block_type != BlockType.FORMULA:
            continue
        nearest = nearest_text_for_block(block, blocks)
        decision = resolve_formula_block(
            block,
            nearest_text=nearest,
            conf_high=conf_high,
            conf_low=conf_low,
            similar_th=similar_th,
        )
        block.metadata = {**block.metadata, **decision, "nearest_text": nearest}
        kind = decision["formula_decision"]
        if kind == "lock":
            locked += 1
        elif kind == "needs_llm":
            needs_llm += 1
        elif kind == "not_formula":
            not_formula += 1
        else:
            review += 1

    logger.info(
        "Formula decisions lock=%s needs_llm=%s review=%s not_formula=%s",
        locked,
        needs_llm,
        review,
        not_formula,
    )
    return blocks
