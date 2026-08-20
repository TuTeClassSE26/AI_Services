"""Convert a subset of Office Math ML (OMML) into LaTeX.

This module is pure XML-in / string-out. It never calls OCR or an LLM.
Unsupported or malformed OMML returns ``None`` so the extractor can keep the
formula block without inventing LaTeX.
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET

logger = logging.getLogger(__name__)

_LATEX_ESCAPES = {
    "\\": r"\backslash{}",
    "{": r"\{",
    "}": r"\}",
    "%": r"\%",
    "$": r"\$",
    "&": r"\&",
    "#": r"\#",
    "_": r"\_",
}

_NARY_LATEX = {
    "∑": r"\sum",
    "∏": r"\prod",
    "∫": r"\int",
    "∮": r"\oint",
    "⋃": r"\bigcup",
    "⋂": r"\bigcap",
}


def omml_to_latex(element: ET.Element) -> str | None:
    """Convert an ``m:oMath`` / ``m:oMathPara`` element to LaTeX.

    Args:
        element: OMML XML element (namespace-qualified tags allowed).

    Returns:
        A LaTeX string, or ``None`` when the subset converter cannot produce
        a usable result.
    """
    try:
        latex = _convert(element).strip()
    except (ValueError, TypeError) as error:
        logger.warning(
            "OMML conversion failed error_type=%s",
            type(error).__name__,
        )
        return None
    return latex or None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(element: ET.Element, name: str) -> ET.Element | None:
    for child in element:
        if _local(child.tag) == name:
            return child
    return None


def _find_nested(element: ET.Element, *names: str) -> ET.Element | None:
    current: ET.Element | None = element
    for name in names:
        if current is None:
            return None
        current = _find(current, name)
    return current


def _convert(element: ET.Element) -> str:
    name = _local(element.tag)
    if name in _SKIP_TAGS:
        return ""
    converter = _CONVERTERS.get(name)
    if converter is None:
        raise ValueError(f"unsupported OMML element {name}")
    return converter(element)


def _join_children(element: ET.Element) -> str:
    return "".join(_convert(child) for child in element)


def _text_of(element: ET.Element) -> str:
    parts: list[str] = []
    if element.text:
        parts.append(_escape_text(element.text))
    for child in element:
        if _local(child.tag) == "t":
            parts.append(_escape_text("".join(child.itertext())))
        else:
            parts.append(_convert(child))
        if child.tail:
            parts.append(_escape_text(child.tail))
    return "".join(parts)


def _escape_text(value: str) -> str:
    return "".join(_LATEX_ESCAPES.get(char, char) for char in value)


def _convert_run(element: ET.Element) -> str:
    text_el = _find(element, "t")
    if text_el is None:
        return _join_children(element)
    return _escape_text("".join(text_el.itertext()))


def _require(element: ET.Element, name: str) -> ET.Element:
    child = _find(element, name)
    if child is None:
        raise ValueError(f"OMML element {_local(element.tag)} is missing {name}")
    return child


def _convert_fraction(element: ET.Element) -> str:
    num = _require(element, "num")
    den = _require(element, "den")
    return rf"\frac{{{_convert(num)}}}{{{_convert(den)}}}"


def _convert_sub(element: ET.Element) -> str:
    base = _require(element, "e")
    sub = _require(element, "sub")
    return rf"{{{_convert(base)}}}_{{{_convert(sub)}}}"


def _convert_sup(element: ET.Element) -> str:
    base = _require(element, "e")
    sup = _require(element, "sup")
    return rf"{{{_convert(base)}}}^{{{_convert(sup)}}}"


def _convert_subsup(element: ET.Element) -> str:
    base = _require(element, "e")
    sub = _find(element, "sub")
    sup = _find(element, "sup")
    if sub is None and sup is None:
        raise ValueError("sSubSup is missing sub and sup")
    latex = rf"{{{_convert(base)}}}"
    if sub is not None:
        latex += rf"_{{{_convert(sub)}}}"
    if sup is not None:
        latex += rf"^{{{_convert(sup)}}}"
    return latex


def _convert_rad(element: ET.Element) -> str:
    radicand = _require(element, "e")
    degree = _find(element, "deg")
    inner = _convert(radicand)
    if degree is None or not _convert(degree).strip():
        return rf"\sqrt{{{inner}}}"
    return rf"\sqrt[{_convert(degree)}]{{{inner}}}"


def _convert_delimiter(element: ET.Element) -> str:
    props = _find(element, "dPr")
    begin = _chr(props, "begChr", "(") if props is not None else "("
    end = _chr(props, "endChr", ")") if props is not None else ")"
    inner = "".join(_convert(child) for child in element if _local(child.tag) == "e")
    return rf"\left{begin}{inner}\right{end}"


def _convert_nary(element: ET.Element) -> str:
    props = _find(element, "naryPr")
    symbol = _chr(props, "chr", "∑") if props is not None else "∑"
    op = _NARY_LATEX.get(symbol, symbol)
    sub = _find(element, "sub")
    sup = _find(element, "sup")
    body = _require(element, "e")
    latex = op
    if sub is not None:
        latex += rf"_{{{_convert(sub)}}}"
    if sup is not None:
        latex += rf"^{{{_convert(sup)}}}"
    return rf"{latex} {_convert(body)}"


def _chr(props: ET.Element, name: str, default: str) -> str:
    node = _find_nested(props, name)
    if node is None:
        return default
    value = node.attrib.get(
        "{http://schemas.openxmlformats.org/officeDocument/2006/math}val"
    ) or node.attrib.get("val")
    return value if value else default


_SKIP_TAGS = frozenset(
    {
        "accPr",
        "argPr",
        "barPr",
        "borderBoxPr",
        "boxPr",
        "ctrlPr",
        "dPr",
        "degHide",
        "eqArrPr",
        "fPr",
        "funcPr",
        "groupChrPr",
        "limLowPr",
        "limUppPr",
        "mPr",
        "naryPr",
        "oMathParaPr",
        "rPr",
        "radPr",
        "sPrePr",
        "sSubPr",
        "sSubSupPr",
        "sSupPr",
    }
)

_CONVERTERS = {
    "oMath": _join_children,
    "oMathPara": _join_children,
    "e": _join_children,
    "num": _join_children,
    "den": _join_children,
    "sub": _join_children,
    "sup": _join_children,
    "deg": _join_children,
    "r": _convert_run,
    "t": _text_of,
    "f": _convert_fraction,
    "sSub": _convert_sub,
    "sSup": _convert_sup,
    "sSubSup": _convert_subsup,
    "rad": _convert_rad,
    "d": _convert_delimiter,
    "nary": _convert_nary,
    "box": _join_children,
    "borderBox": _join_children,
}
