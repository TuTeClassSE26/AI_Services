"""Need Assessor implementing G0 (Capability/Policy) and G2 (Need Assessment) Gates."""

from __future__ import annotations

import re

from app.schemas.assignment_generation import TeacherRequest
from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    Necessity,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.template_router import match_snapshot
from app.services.stem_visual.templates import (
    TemplateMatchStatus,
)
from app.services.stem_visual_stages import NeedAssessmentResult, NeedAssessorProtocol

# Match relationships to a supplied visual, rather than the word "hình" alone.
VISUAL_NOUN = r"(?:hình(?:\s+vẽ)?|sơ\s+đồ|biểu\s+đồ|đồ\s+thị|bảng\s+biến\s+thiên)"
VISUAL_DEPENDENCY_PATTERNS = (
    # Instructions to read facts from a visual, allowing short intervening words.
    rf"\b(?:dựa\s+(?:vào|trên)|căn\s+cứ\s+vào|quan\s+sát|nhìn\s+vào|xem|theo|từ)\b[^.!?]{{0,45}}?\b{VISUAL_NOUN}\b",
    # A diagram identified by its location or number is supplied with the question.
    rf"\b{VISUAL_NOUN}\s+(?:ở\s+)?(?:bên|dưới|trên|sau|đây|số\s*\d+|\d+)\b",
    rf"\b(?:trong|ở|như|trên)\s+{VISUAL_NOUN}\b(?!\s+(?:tam\s+giác|vuông|chóp|cầu|hộp|học|thang|tròn|chữ\s+nhật))",
    # "Ống trụ minh họa bên", "như minh họa bên dưới": the figure sits next to the question.
    r"\b(?:được\s+)?minh\s+họa\s+(?:ở|trong|bằng|bên)\b",
)


def references_provided_visual(stem: str) -> bool:
    """Return whether the question asks the student to use a supplied visual."""
    normalized = re.sub(r"\s+", " ", stem).casefold()
    return any(re.search(pattern, normalized) for pattern in VISUAL_DEPENDENCY_PATTERNS)


def requests_visual(stem: str) -> bool:
    """Recognize explicit instructions to create a diagram, graph, or region."""
    normalized = re.sub(r"\s+", " ", stem).casefold()
    return bool(
        re.search(
            r"\b(?:hãy\s+)?(?:vẽ|dựng)\s+(?:hình|sơ\s+đồ|đồ\s+thị|vect[oơ]|quỹ\s+đạo|các?\s+điểm|đường\s+tròn)\b"
            r"|\bbiểu\s+diễn\s+miền\s+nghiệm\b",
            normalized,
        )
    )


# The student is asked to produce the drawing: the figure is the answer, not the question.
_DRAW_TASK = re.compile(
    r"\b(?:hãy\s+)?(?:vẽ|phác\s+(?:họa|thảo))\s+(?:(?:các\s+)?đồ\s+thị|parabol\b|\((?:P|C|d|H)\)|"
    r"đường\s+thẳng\s+(?:d|Δ|y\s*=)|(?:các\s+)?vect[oơ]|bảng\s+biến\s+thiên)"
    r"|\bbiểu\s+diễn\s+(?:hình\s+học\s+)?(?:(?:tập\s+)?miền\s+nghiệm|[^.?!]{0,60}?\btrên\s+(?:trục\s+số|"
    r"(?:cùng\s+)?(?:một\s+)?(?:hệ\s+trục|mặt\s+phẳng)))"
    r"|\blập\s+bảng\s+(?:biến\s+thiên|xét\s+dấu)",
    re.IGNORECASE,
)


def asks_student_to_draw(stem: str) -> bool:
    """The task is to draw a graph, region, table or number line (the figure is the answer)."""
    normalized = re.sub(r"\s+", " ", stem)
    return bool(_DRAW_TASK.search(normalized)) and not references_provided_visual(stem)


# Unsupported scope keywords when not matched by a concrete supported template
UNSUPPORTED_SCOPE_KEYWORDS = [
    r"hình\s+chóp",
    r"hình\s+cầu",
    r"hình\s+lập\s+phương",
    r"hình\s+hộp\s+chữ\s+nhật",
    r"tứ\s+diện",
    r"khối\s+trụ",
    r"khối\s+nón",
    r"lăng\s+trụ",
    r"oxyz",
    r"không\s+gian",
    r"đồ\s+thị\s+hàm\s+số",
    r"bảng\s+biến\s+thiên",
    r"vật\s+lý",
    r"hóa\s+học",
]


def is_multi_step_construction(stem: str) -> bool:
    """A plane figure built in two or more construction steps, not a bare shape."""
    from app.services.stem_visual.templates.plane_construction import (
        parse_plane_construction_evidence,
    )

    evidence = parse_plane_construction_evidence(stem)
    return (
        evidence.match_status == TemplateMatchStatus.SUPPORTED
        and len(evidence.statements) >= 2
    )


class DefaultNeedAssessor(NeedAssessorProtocol):
    """Assessor evaluating visual need, supportability, and policy constraints."""

    def assess_need(
        self,
        snapshot: FinalQuestionSnapshot,
        policy: VisualPolicy = VisualPolicy.OFF,
        request: TeacherRequest | None = None,
    ) -> NeedAssessmentResult:
        """Evaluate G0 & G2 need assessment for a question snapshot."""
        stem = snapshot.visual_source
        stem_lower = stem.lower()

        # A figure handed to the student would give away a "draw the graph / region"
        # task. Only an explicit teacher request (REQUIRED) draws it anyway.
        if (
            policy != VisualPolicy.REQUIRED
            and not snapshot.carries_figure_data
            and asks_student_to_draw(snapshot.stem)
        ):
            return NeedAssessmentResult(
                status=VisualStatus.NOT_REQUIRED,
                is_required=False,
                necessity=Necessity.OPTIONAL,
                reason="The student is asked to draw this figure; showing it would reveal the answer.",
                detail_code="VISUAL_IS_ANSWER",
            )

        # Check for explicit figure references in stem
        has_figure_ref = (
            snapshot.carries_figure_data
            or snapshot.draws_scaffold
            or references_provided_visual(snapshot.stem)
            or requests_visual(snapshot.stem)
        )

        # Check for unsupported scope keywords
        has_unsupported_scope = any(
            re.search(pattern, stem_lower) for pattern in UNSUPPORTED_SCOPE_KEYWORDS
        )

        # The same template the extractor will draw with (parsed once, cached).
        evidence = match_snapshot(snapshot).evidence

        # G0 Check: Policy OFF
        if policy == VisualPolicy.OFF:
            if has_figure_ref:
                return NeedAssessmentResult(
                    status=VisualStatus.DISABLED,
                    is_required=True,
                    necessity=Necessity.REQUIRED,
                    reason="Visual feature policy is OFF, but question stem explicitly references a figure.",
                    detail_code="VISUAL_FEATURE_DISABLED",
                )
            return NeedAssessmentResult(
                status=VisualStatus.NOT_REQUIRED,
                is_required=False,
                necessity=Necessity.OPTIONAL,
                reason="Visual feature policy is OFF and question does not explicitly require a visual.",
                detail_code="VISUAL_NOT_REQUIRED",
            )

        # Check for unsupported domains or figure dependency when template is not supported
        if evidence.match_status != TemplateMatchStatus.SUPPORTED and (
            has_unsupported_scope or has_figure_ref
        ):
            is_req = has_figure_ref or policy == VisualPolicy.REQUIRED
            return NeedAssessmentResult(
                status=VisualStatus.UNSUPPORTED,
                is_required=is_req,
                necessity=Necessity.REQUIRED if is_req else Necessity.OPTIONAL,
                reason="Question involves domain outside supported scope or unsupported visual request.",
                detail_code="UNSUPPORTED_VISUAL_SCOPE",
            )

        if evidence.match_status == TemplateMatchStatus.INVALID:
            is_req = has_figure_ref or policy == VisualPolicy.REQUIRED
            ev_reason = getattr(evidence, "reason", None)
            ev_detail = getattr(evidence, "detail_code", None)
            return NeedAssessmentResult(
                status=VisualStatus.FAILED,
                is_required=is_req,
                necessity=Necessity.REQUIRED if is_req else Necessity.OPTIONAL,
                reason=ev_reason
                or "Question contains invalid geometric specification or given quantity.",
                detail_code=ev_detail or "INVALID_GIVEN_QUANTITY",
            )

        if evidence.match_status == TemplateMatchStatus.AMBIGUOUS:
            is_req = has_figure_ref or policy == VisualPolicy.REQUIRED
            ev_reason = getattr(evidence, "reason", None)
            ev_detail = getattr(evidence, "detail_code", None)
            return NeedAssessmentResult(
                status=VisualStatus.FAILED,
                is_required=is_req,
                necessity=Necessity.REQUIRED if is_req else Necessity.OPTIONAL,
                reason=ev_reason
                or "Question contains ambiguous geometric declarations.",
                detail_code=ev_detail or "PROBLEM_EXTRACTION_AMBIGUOUS",
            )

        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            if policy == VisualPolicy.AUTO and not has_figure_ref:
                return NeedAssessmentResult(
                    status=VisualStatus.NOT_REQUIRED,
                    is_required=False,
                    necessity=Necessity.OPTIONAL,
                    reason="Question does not depend on a figure; no visual was requested.",
                    detail_code="VISUAL_NOT_REQUIRED",
                )
            is_req = has_figure_ref or policy == VisualPolicy.REQUIRED
            coordinate_motion = bool(
                re.search(r"\bOxy\b", stem, re.IGNORECASE)
                and re.search(r"\b[A-Z]\s*\(\s*-?\d+\s*[;,]\s*-?\d+\s*\)", stem)
            )
            return NeedAssessmentResult(
                status=VisualStatus.UNSUPPORTED,
                is_required=is_req,
                necessity=Necessity.REQUIRED if is_req else Necessity.OPTIONAL,
                reason=(
                    "Coordinate motion diagram template is not implemented."
                    if coordinate_motion
                    else "Question stem does not match a supported Math visual template."
                ),
                detail_code=(
                    "UNSUPPORTED_COORDINATE_MOTION_TEMPLATE"
                    if coordinate_motion
                    else "UNSUPPORTED_VISUAL_SCOPE"
                ),
            )

        # Geometry alone does not make a figure necessary under AUTO policy, but a
        # multi-step construction (tangents, altitudes, intersections...) is hard to
        # follow without one: offer an optional figure the teacher may keep or remove.
        if (
            policy == VisualPolicy.AUTO
            and not has_figure_ref
            and is_multi_step_construction(stem)
        ):
            return NeedAssessmentResult(
                status=VisualStatus.PENDING,
                is_required=False,
                necessity=Necessity.OPTIONAL,
                reason="Multi-step plane construction: an optional figure helps the reader.",
            )
        # A teacher can still request one explicitly with REQUIRED.
        if policy == VisualPolicy.AUTO and not has_figure_ref:
            return NeedAssessmentResult(
                status=VisualStatus.NOT_REQUIRED,
                is_required=False,
                necessity=Necessity.OPTIONAL,
                reason="Question does not depend on a figure; no visual was requested.",
                detail_code="VISUAL_NOT_REQUIRED",
            )

        # Supported geometry question with valid template evidence
        is_required = has_figure_ref or policy == VisualPolicy.REQUIRED
        necessity = Necessity.REQUIRED if is_required else Necessity.OPTIONAL

        return NeedAssessmentResult(
            status=VisualStatus.PENDING,
            is_required=is_required,
            necessity=necessity,
            reason="Question is supported under High School Math STEM visual scope.",
        )
