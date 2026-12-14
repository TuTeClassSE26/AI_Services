"""Evidence for a figure handed over as a structured description (``figure_ir``).

A question's figure text may end with a marker and a JSON description of the figure
(see ``app.services.figure_ir``). When it does, and the description is complete and
drawable, it wins over every wording template: the generic renderer of its family draws it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from app.services.figure_ir.models import FigureIR
from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus


@dataclass(frozen=True)
class ParsedFigureIREvidence:
    """Evidence of a figure handed over as a structured description."""

    template_id: str = "figure_ir_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    kind: str = ""
    ir_json: str = ""
    points: tuple[str, ...] = ()
    detail_code: str | None = None
    reason: str | None = None


def parse_figure_ir_evidence(text: str) -> ParsedFigureIREvidence:
    """SUPPORTED when the text carries a drawable description; UNSUPPORTED otherwise."""
    from app.services.figure_ir.codec import MARKER, decode

    if MARKER not in (text or ""):
        return ParsedFigureIREvidence()
    ir = decode(text)
    if ir is None:
        return ParsedFigureIREvidence(
            detail_code="FIGURE_IR_INVALID",
            reason="Figure description is not valid JSON for its schema",
        )
    return evidence_from_ir(ir)


def evidence_from_ir(
    ir: FigureIR, template_id: str = "figure_ir_v1"
) -> ParsedFigureIREvidence:
    """Evidence for a figure description, whether the AI wrote it or a wording template read it.

    Args:
        ir: The figure description.
        template_id: Which reader produced it (kept for tracing).

    Returns:
        SUPPORTED evidence with the canonical JSON and drawn points, or the reason it
        cannot be drawn.
    """
    from app.services.figure_ir.check import problems
    from app.services.figure_ir.render import render_ir

    found = problems(ir)
    if found:
        return ParsedFigureIREvidence(
            template_id=template_id,
            kind=ir.kind,
            detail_code="FIGURE_IR_INCOMPLETE",
            reason="; ".join(found),
        )
    try:
        canvas = render_ir(ir)
    except (ValueError, ArithmeticError) as error:
        return ParsedFigureIREvidence(
            template_id=template_id,
            kind=ir.kind,
            detail_code="FIGURE_IR_UNDRAWABLE",
            reason=str(error),
        )
    payload = ir.model_dump(mode="json", exclude_none=True)
    return ParsedFigureIREvidence(
        template_id=template_id,
        match_status=TemplateMatchStatus.SUPPORTED,
        kind=ir.kind,
        ir_json=json.dumps(
            {"kind": ir.kind, ir.kind: payload[ir.kind]},
            ensure_ascii=False,
            sort_keys=True,
        ),
        points=tuple(canvas.points),
    )
