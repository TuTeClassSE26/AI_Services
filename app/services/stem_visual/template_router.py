"""Pick the wording template that draws a question: one ordered list, read once per text.

The need assessor (does this question need a figure?) and the problem extractor (which
figure?) both ask ``match_template``, so they always agree, and the text is parsed once.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from app.schemas.stem_visual import FinalQuestionSnapshot
from app.services.stem_visual.templates import (
    AnyParsedEvidence,
    ParsedRoundSchematicEvidence,
    ParsedSchematicEvidence,
    TemplateMatchStatus,
    figure_point_names,
    parse_arbitrary_section,
    parse_conic_evidence,
    parse_coordinate_evidence,
    parse_extended_graph_evidence,
    parse_figure_ir_evidence,
    parse_function_graph_evidence,
    parse_general_triangle_evidence,
    parse_line_circle_evidence,
    parse_linear_region_evidence,
    parse_linear_system_evidence,
    parse_number_line_evidence,
    parse_piecewise,
    parse_plane_construction_evidence,
    parse_rational_sign,
    parse_right_triangle_evidence,
    parse_round_schematic_evidence,
    parse_schematic_evidence,
    parse_sign_table_evidence,
    parse_transformed_conic,
    parse_variation_table_evidence,
    parse_venn_cardinality_evidence,
    parse_venn_evidence,
)
from app.services.stem_visual.templates.coordinate import in_space
from app.services.stem_visual.templates.round_schematic import (
    ROUND_COMPOSITE_KINDS,
    round_composite_kind,
)
from app.services.stem_visual.templates.round_wording import parse_round_evidence
from app.services.stem_visual.templates.solid_wording import parse_solid_evidence

_BASE_SHAPE_KINDS = frozenset(
    {
        "circle",
        "square",
        "rectangle",
        "parallelogram",
        "rhombus",
        "trapezoid",
        "triangle",
        "quadrilateral",
        "semicircle",
    }
)
# How many named points a generic base shape can show; more names in the text
# means the generic figure would leave part of the construction out.
_BASE_SHAPE_POINTS = {"circle": 1, "semicircle": 3, "triangle": 3}

Parser = Callable[[str], AnyParsedEvidence]


def _space_coordinates(stem: str) -> bool:
    # Space coordinates are read before plane lines and circles: "x + y = 4" there is a plane.
    return in_space(stem)


def _round_composite(stem: str) -> bool:
    # A composite round solid wins over flat shapes it mentions (a strip "hình chữ nhật").
    return round_composite_kind(stem.replace("\\\\", "\\")) in ROUND_COMPOSITE_KINDS


# Tried in order after the triangle and section templates; the first that recognises the
# text wins. A guard, when given, must also hold for the template to be tried.
_CHAIN: tuple[tuple[Parser, Callable[[str], bool] | None], ...] = (
    (parse_solid_evidence, None),
    (parse_rational_sign, None),
    (parse_sign_table_evidence, None),
    (parse_variation_table_evidence, None),
    (parse_piecewise, None),
    (parse_function_graph_evidence, None),
    (parse_extended_graph_evidence, None),
    (parse_coordinate_evidence, _space_coordinates),
    (parse_line_circle_evidence, None),
    (parse_number_line_evidence, None),
    (parse_venn_cardinality_evidence, None),
    (parse_venn_evidence, None),
    (parse_coordinate_evidence, None),
    (parse_transformed_conic, None),
    (parse_conic_evidence, None),
    (parse_linear_region_evidence, None),
    (parse_linear_system_evidence, None),
    (parse_round_evidence, _round_composite),
    (parse_schematic_evidence, None),
    (parse_round_evidence, None),
    (parse_round_schematic_evidence, None),
)


@dataclass(frozen=True, slots=True)
class TemplateMatch:
    """The template chosen for a question.

    Attributes:
        evidence: What the chosen template read (UNSUPPORTED when none did).
        text: The wording the templates read: empty when the figure is described in JSON.
        described: The question carries a structured figure description (figure_ir).
    """

    evidence: AnyParsedEvidence
    text: str
    described: bool


def match_snapshot(snapshot: FinalQuestionSnapshot) -> TemplateMatch:
    """Pick the template that draws a question (see ``match_template``)."""
    hint = snapshot.stem if snapshot.carries_figure_data else ""
    return match_template(snapshot.visual_source, hint)


@lru_cache(maxsize=256)
def match_template(stem: str, hint: str = "") -> TemplateMatch:
    """Pick the template that draws ``stem``; the same text gives the same (cached) answer.

    Args:
        stem: The question's figure source (stem plus any figure data).
        hint: The stem when the figure data are hidden; only the vectors it names are read.

    Returns:
        The chosen template's evidence, the text it read, and whether the figure is described.
    """
    described_evidence = parse_figure_ir_evidence(stem)
    described = (
        described_evidence.ir_json != "" or described_evidence.detail_code is not None
    )
    # A described figure is drawn from its JSON alone: the wording templates never read it.
    text = "" if described else stem
    evidence = _wording_template(text, hint)
    evidence = prefer_plane_construction(text, evidence)
    if described:
        evidence = described_evidence
    return TemplateMatch(evidence=evidence, text=text, described=described)


def _wording_template(stem: str, hint: str) -> AnyParsedEvidence:
    evidence: AnyParsedEvidence = parse_right_triangle_evidence(stem)
    if evidence.match_status != TemplateMatchStatus.SUPPORTED:
        general = parse_general_triangle_evidence(stem)
        if (
            general.match_status == TemplateMatchStatus.SUPPORTED
            or evidence.match_status == TemplateMatchStatus.UNSUPPORTED
        ):
            evidence = general
    if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
        # A plane through three edge midpoints that cuts four edges (its fourth vertex is
        # computed); a section with a common vertex is drawn by the solid reader.
        evidence = parse_arbitrary_section(stem)
    for parse, guard in _CHAIN:
        if evidence.match_status != TemplateMatchStatus.UNSUPPORTED:
            break
        if guard is None or guard(stem):
            # Only the coordinate reader uses the stem of hidden figure data (named vectors).
            evidence = (
                parse(stem, hint) if parse is parse_coordinate_evidence else parse(stem)
            )
    return evidence


def prefer_plane_construction(
    stem: str, evidence: AnyParsedEvidence
) -> AnyParsedEvidence:
    """Use the construction template when no fixed template fully drew the text.

    The construction grammar is strict (every sentence must parse), so a SUPPORTED
    result is trusted over another template's INVALID or AMBIGUOUS verdict. The
    generic schematic templates draw only the base shape (a bare circle or square);
    a construction with further steps replaces them so no step is dropped.

    Args:
        stem: The wording the templates read.
        evidence: What the fixed templates found.

    Returns:
        The construction's evidence when it draws more of the text, else ``evidence``.
    """
    generic = (
        isinstance(evidence, (ParsedSchematicEvidence, ParsedRoundSchematicEvidence))
        and getattr(evidence, "kind", None) in _BASE_SHAPE_KINDS
    )
    if evidence.match_status == TemplateMatchStatus.SUPPORTED and not generic:
        return evidence
    plane = parse_plane_construction_evidence(stem)
    # A fixed template's INVALID/AMBIGUOUS verdict on one bare shape (missing unit,
    # conflicting data) stands; the construction wins only with real extra steps.
    needs_steps = generic or evidence.match_status in (
        TemplateMatchStatus.INVALID,
        TemplateMatchStatus.AMBIGUOUS,
    )
    # A generic schematic ignores the given lengths; one fully measured shape (not a
    # sketch) drawn to scale by the construction is the better figure.
    if plane.match_status == TemplateMatchStatus.SUPPORTED and (
        not needs_steps
        or len(plane.statements) >= 2
        or (generic and not plane.is_sketch)
    ):
        return plane
    if (
        evidence.match_status == TemplateMatchStatus.UNSUPPORTED
        and plane.match_status == TemplateMatchStatus.INVALID
    ):
        return plane
    if (
        generic
        and evidence.match_status == TemplateMatchStatus.SUPPORTED
        and (
            plane.has_undrawn_step
            or plane.match_status == TemplateMatchStatus.INVALID
            or (
                getattr(evidence, "kind", None) in _BASE_SHAPE_POINTS
                and len(figure_point_names(stem))
                > _BASE_SHAPE_POINTS[getattr(evidence, "kind", "")]
            )
        )
    ):
        # A bare circle/square for a text with more construction steps is an incomplete
        # figure; saying "not drawable" is safer than publishing it.
        return plane
    return evidence
