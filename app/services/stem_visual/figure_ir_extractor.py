"""LLM step that turns a figure the wording templates cannot draw into a structured description.

Same contract as the plane-construction rewriter: the LLM only restates the figure, and a
guard decides whether the result is used. The description is accepted only when

* it validates against its family schema and the family check finds nothing missing,
* every number in it already appears in the question (nothing invented),
* a round solid shows exactly the solids the question names, the right way up.

Otherwise the pipeline goes on with the original text, exactly as before.
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache

from pydantic import BaseModel, Field, create_model

from app.core.exceptions import AIServiceError
from app.schemas.stem_visual import FinalQuestionSnapshot, VisualPolicy
from app.services.figure_ir.check import invented, problems
from app.services.figure_ir.codec import MARKER, encode
from app.services.figure_ir.detect import guess_kind
from app.services.figure_ir.models import FAMILY_MODELS, FigureIR
from app.services.stem_visual.construction_rewriter import (
    ConstructionRewriterProtocol,
    StructuredLlmClient,
)
from app.services.stem_visual.need_assessor import references_provided_visual
from app.services.stem_visual.problem_extractor import RuleBasedProblemExtractor
from app.services.stem_visual.templates.round_schematic import figure_stem_mismatch

logger = logging.getLogger(__name__)

MAX_SOURCE_CHARS = 2500
# Templates that draw a fixed picture rather than the stated figure.
_APPROXIMATE_DOMAINS = frozenset({"math.schematic_geometry"})
_POINT_NAME = re.compile(r"(?<![A-Za-zà-ỹÀ-Ỹđ(])[A-Z](?:'|\d)?(?![a-zà-ỹđ)])")


def template_misses_points(source: str, objects: object) -> bool:
    """The template's figure leaves out a point the question names (H, K, M...)."""
    drawn = {getattr(o, "id", "").replace("p", "'") for o in objects if getattr(o, "type", "") == "point"}  # type: ignore[attr-defined]
    named = set(_POINT_NAME.findall(source.replace("$", " ")))
    return bool(named - drawn)


SYSTEM_PROMPT = """\
Bạn đọc một đề toán (Việt Nam, THCS/THPT) và mô tả HÌNH VẼ của đề bằng figure_ir (JSON theo lược đồ).
Không giải bài, không thêm dữ kiện: mọi số trong figure_ir phải có trong đề; số đề không cho thì bỏ trống.
Giữ đúng tên điểm của đề. Mô tả mọi khối, điểm, đoạn, vectơ, đường, miền tô mà đề nhắc tới.
Khối tròn: các phần xếp từ trên xuống dưới trên một trục, hướng đỉnh nón đúng như đề; dải/vành quanh thân
đặt trong collars; hai vật cạnh nhau (nung chảy, đúc lại) dùng side_by_side, vật nằm trong vật kia dùng inside.
Không mô tả được hình thì trả figure_ir = null."""


@lru_cache(maxsize=8)
def draft_model(kind: str) -> type[BaseModel]:
    """``{figure_ir: <family description> | null}`` for one family."""
    return create_model(
        f"FigureDescription{kind.capitalize()}",
        figure_ir=(FAMILY_MODELS[kind] | None, Field(default=None)),  # type: ignore[index]
    )


def collapsed_points(ir: FigureIR) -> bool:
    """Two named points share one position: the model filled points it could not compute
    with a placeholder such as (0; 0), so vectors and segments between them vanish."""
    if ir.kind not in ("oxy", "oxyz"):
        return False
    body = getattr(ir, ir.kind, None)
    seen: set[tuple[float, ...]] = set()
    for point in getattr(body, "points", None) or ():
        key = tuple(
            round(float(getattr(point, axis)), 6)
            for axis in ("x", "y", "z")
            if hasattr(point, axis)
        )
        if key in seen:
            return True
        seen.add(key)
    return False


def accept_description(source: str, kind: str, body: object) -> str | None:
    """The encoded figure source when the guard passes, else None."""
    if body is None:
        return None
    try:
        ir = FigureIR.model_validate(
            {
                "kind": kind,
                kind: body.model_dump() if isinstance(body, BaseModel) else body,
            }
        )
    except ValueError:
        return None
    if problems(ir) or invented(ir, source) or collapsed_points(ir):
        return None
    encoded = encode(ir)
    if kind == "round":
        if figure_stem_mismatch(source, encoded):
            return None
    return encoded


class LlmFigureDescriber:
    """Describe a solid, coordinate or graph figure with an LLM; the guard decides."""

    def __init__(self, llm: StructuredLlmClient, model: str | None = None) -> None:
        self.llm, self.model = llm, model

    async def rewrite(
        self, snapshot: FinalQuestionSnapshot, policy: VisualPolicy
    ) -> str | None:
        """Return an encoded description, or None when the LLM fails or the guard rejects it."""
        source = snapshot.visual_source
        if policy == VisualPolicy.OFF or not source or len(source) > MAX_SOURCE_CHARS:
            return None
        if MARKER in source:
            return None  # already described
        kind = guess_kind(source)
        if kind is None:
            return None
        if policy == VisualPolicy.AUTO:
            if not (
                snapshot.carries_figure_data
                or references_provided_visual(snapshot.stem)
            ):
                return None
        extracted = await RuleBasedProblemExtractor().extract_problem_data(snapshot)
        data = extracted.candidate_data
        if (
            extracted.is_successful
            and data is not None
            and data.domain not in _APPROXIMATE_DOMAINS
            and not template_misses_points(source, data.objects)
        ):
            return None  # a template already draws it, with every named point
        try:
            result = await self.llm.create_structured_completion(
                [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": source},
                ],
                draft_model(kind),
                model=self.model,
                temperature=0.0,
            )
        except AIServiceError:
            # An LLM problem must never fail the visual job: keep the original text.
            logger.warning(
                "figure description failed; keeping original text job_id=%s sequence=%s kind=%s",
                snapshot.job_id,
                snapshot.sequence,
                kind,
                exc_info=True,
            )
            return None
        accepted = accept_description(source, kind, getattr(result, "figure_ir", None))
        if accepted is None:
            logger.info(
                "figure description rejected by guard job_id=%s kind=%s",
                snapshot.job_id,
                kind,
            )
        return accepted


class ChainedRewriter:
    """Try each rewriter in order; the first accepted text wins."""

    def __init__(self, *rewriters: ConstructionRewriterProtocol) -> None:
        self.rewriters = rewriters

    async def rewrite(
        self, snapshot: FinalQuestionSnapshot, policy: VisualPolicy
    ) -> str | None:
        """Return the first accepted rewrite, or None."""
        for rewriter in self.rewriters:
            text = await rewriter.rewrite(snapshot, policy)
            if text:
                return text
        return None
