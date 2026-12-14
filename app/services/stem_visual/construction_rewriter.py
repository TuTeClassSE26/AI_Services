"""LLM-assisted rewrite of a plane-geometry text into the construction grammar.

The deterministic plane construction solver only understands textbook sentences
in a fixed grammar. Real questions often phrase the same figure differently. This
module asks an LLM to restate the figure as grammar sentences, then trusts the
rewrite only when a strict guard passes:

* every point name and number in the rewrite already appears in the question,
* every point name and number in the question's figure sentences survives,
* the solver accepts the whole rewrite.

The LLM never draws anything and never sees the answer: it only rephrases. When
the guard fails, or the LLM is unavailable, the pipeline continues with the
original text and reports the question as not drawable, exactly as before.
"""

from __future__ import annotations

import logging
import re
from typing import Protocol, TypeVar

from pydantic import BaseModel, Field

from app.core.exceptions import AIServiceError
from app.schemas.stem_visual import FinalQuestionSnapshot, VisualPolicy
from app.services.stem_visual.templates.plane_construction import (
    _SKIP_SENTENCE,
    normalize_construction_text,
    parse_plane_construction_evidence,
    split_construction_sentences,
)
from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

MAX_SOURCE_CHARS = 1500
MAX_STATEMENTS = 16

_PLANE_HINT = re.compile(
    r"tam\s+giác|tứ\s+giác|hình\s+(?:vuông|chữ\s+nhật|thang|thoi|bình\s+hành)|đường\s+tròn|\(\s*[A-Z]\s*[;,)]",
    re.IGNORECASE,
)
_OUT_OF_SCOPE = re.compile(
    r"\b(?:Oxy|Oxyz)\b|hình\s+chóp|lăng\s+trụ|tứ\s+diện|hình\s+hộp|lập\s+phương|hình\s+(?:nón|trụ|cầu)|y\s*=|hàm\s+số",
    re.IGNORECASE,
)
_STEP_VERB = re.compile(
    r"(?:^|[.;,]\s*)(?:kẻ|vẽ|hạ|dựng|gọi|lấy|nối|từ|trên\s+tia|qua)\b", re.IGNORECASE
)
# Templates that draw a fixed picture rather than the stated construction.
_APPROXIMATE_DOMAINS = frozenset({"math.schematic_geometry", "math.round_schematic"})
_POINT = re.compile(r"(?<![a-zà-ỹđA-Z])[A-Z](?:'|\d)?(?![a-zà-ỹđ])")
_NUMBER = re.compile(r"(?<![\d.,])\d+(?:[.,]\d+)?(?![\d])")

_SYSTEM_PROMPT = """\
Bạn chuyển phần MÔ TẢ HÌNH của một đề hình học phẳng (THCS/THPT, Việt Nam) thành các câu dựng hình chuẩn.
Không giải bài, không thêm dữ kiện, không thêm tên điểm, không thêm số. Bỏ các câu hỏi (Chứng minh, Tính, Tìm...).
Mỗi câu chỉ một bước, theo đúng các mẫu sau (đổi tên điểm, số cho đúng đề):
- Cho tam giác ABC vuông tại A có AB = 6 cm, AC = 8 cm
- Cho tam giác ABC nhọn nội tiếp đường tròn (O; R)
- Cho tam giác ABC có AB = 13, AC = 15, BC = 14
- Cho hình vuông ABCD cạnh 4 cm / Cho hình chữ nhật ABCD có AB = 6 cm, BC = 4 cm
- Cho hình thang cân ABCD có AB = 4 cm, CD = 10 cm, AD = 5 cm
- Cho tứ giác ABCD nội tiếp đường tròn (O)
- Cho đường tròn (O; 5 cm) / Cho đường tròn (O; R) / Cho nửa đường tròn (O) đường kính AB = 10 cm
- Điểm A nằm ngoài đường tròn (O) sao cho OA = 13 cm / Điểm M nằm ngoài đường tròn (O)
- Lấy điểm C thuộc nửa đường tròn / Lấy điểm A thuộc cung lớn BC
- Dây AB = 8 cm / Dây BC không đi qua tâm
- Kẻ các tiếp tuyến AB, AC với (O) (B, C là các tiếp điểm)
- Tiếp tuyến tại A cắt đường thẳng BC tại D / Tiếp tuyến tại B và C cắt nhau tại M
- Kẻ đường cao AH / Kẻ đường trung tuyến AM / Kẻ đường phân giác AD
- Các đường cao AD, BE, CF cắt nhau tại H
- Kẻ OH vuông góc với AB tại H / Kẻ HD vuông góc với AB (D thuộc AB)
- Gọi M là trung điểm của BC / Gọi H là giao điểm của OA và BC
- Gọi I là giao điểm của AC và BD / Đường thẳng AM cắt CD tại E
- Trên cạnh AB lấy điểm M sao cho AM = 2 cm / Trên tia đối của tia BA lấy điểm D sao cho BD = BC
- Đường thẳng qua A song song với BC cắt CD tại E
- Kẻ đường kính AD / Vẽ đường tròn ngoại tiếp tam giác ABC / Nối AC, BD
Diễn đạt lại theo NGHĨA, không cần đề dùng đúng chữ của mẫu. Ví dụ:
  Đề: "Đường tròn tâm I đường kính PQ dài 6 cm. K là một điểm trên đường tròn; đoạn vuông góc hạ từ K xuống PQ có chân E.
       Đường thẳng tiếp xúc với đường tròn tại K gặp đường thẳng PQ ở T."
  statements: ["Cho đường tròn (I) đường kính PQ = 6 cm", "Lấy điểm K thuộc đường tròn (I)",
               "Kẻ KE vuông góc với PQ tại E", "Tiếp tuyến tại K cắt đường thẳng PQ tại T"]
  ("cách tâm một khoảng d" = "nằm ngoài/trong đường tròn sao cho OA = d"; "đường thẳng qua A tiếp xúc (O) tại B" = tiếp tuyến AB.)
Chỉ trả drawable=false khi hình thật sự nằm ngoài các mẫu (hình không gian, hệ tọa độ, đồ thị hàm số, đường cong khác).
"""


class ConstructionRewrite(BaseModel):
    """LLM output: construction sentences for the figure, or not drawable.

    The statements come first so the model writes them before judging; the guard,
    not this flag, decides whether they are used.
    """

    statements: list[str] = Field(
        default_factory=list, description="One construction step per item."
    )
    drawable: bool = Field(
        default=True,
        description="False when the figure cannot be stated with the given patterns.",
    )


class StructuredLlmClient(Protocol):
    """Subset of OpenAIClient used for structured completions."""

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[T],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> T:
        """Create a structured completion validated against ``response_model``."""
        ...


class ConstructionRewriterProtocol(Protocol):
    """Optional pre-G3 step that restates the figure text for the solver."""

    async def rewrite(
        self, snapshot: FinalQuestionSnapshot, policy: VisualPolicy
    ) -> str | None:
        """Return grammar text for the figure, or None to keep the original."""
        ...


def _figure_sentences(text: str) -> list[str]:
    return [
        s for s in split_construction_sentences(text) if not _SKIP_SENTENCE.match(s)
    ]


def _points(text: str) -> set[str]:
    return set(_POINT.findall(normalize_construction_text(text))) - {"R"}


def _numbers(text: str) -> set[str]:
    plain = normalize_construction_text(text)
    # Drop digits that belong to point names (A1) before reading numbers.
    plain = re.sub(r"(?<![a-zà-ỹđ])([A-Z])\d", r"\1", plain)
    return {format(float(n.replace(",", ".")), "g") for n in _NUMBER.findall(plain)}


def accept_rewrite(source: str, statements: list[str]) -> str | None:
    """Return the rewrite as one text when the guard passes, else None."""
    clean = [s.strip().rstrip(".") for s in statements if s and s.strip()]
    clean = [s for s in clean if not _SKIP_SENTENCE.match(s)]
    if not clean or len(clean) > MAX_STATEMENTS:
        return None
    text = ". ".join(clean) + "."
    given = " . ".join(_figure_sentences(source))
    if not _points(text) <= _points(source) or not _numbers(text) <= _numbers(source):
        return None  # invented a point or a number
    if not _points(given) <= _points(text) or not _numbers(given) <= _numbers(text):
        return None  # dropped a point or a number of the figure
    evidence = parse_plane_construction_evidence(text)
    if (
        evidence.match_status != TemplateMatchStatus.SUPPORTED
        or len(evidence.statements) < 2
    ):
        return None
    return text


def wants_rewrite(source: str, policy: VisualPolicy) -> bool:
    """Plane geometry the solver did not accept, and worth an LLM call under the policy."""
    if policy == VisualPolicy.OFF or not source or len(source) > MAX_SOURCE_CHARS:
        return False
    if not _PLANE_HINT.search(source) or _OUT_OF_SCOPE.search(source):
        return False
    if (
        parse_plane_construction_evidence(source).match_status
        == TemplateMatchStatus.SUPPORTED
    ):
        return False
    if policy == VisualPolicy.AUTO:
        # Under AUTO only real construction problems (several drawing steps) get a figure.
        return len(_STEP_VERB.findall(normalize_construction_text(source))) >= 1
    return True


class LlmConstructionRewriter:
    """Restate a figure description with an LLM; the guard decides if it is used."""

    def __init__(self, llm: StructuredLlmClient, model: str | None = None) -> None:
        self.llm, self.model = llm, model

    async def rewrite(
        self, snapshot: FinalQuestionSnapshot, policy: VisualPolicy
    ) -> str | None:
        """Return guarded grammar text, or None when the LLM fails or the guard rejects it."""
        source = snapshot.visual_source
        if not wants_rewrite(source, policy):
            return None
        from app.services.stem_visual.problem_extractor import (
            RuleBasedProblemExtractor,
        )

        extracted = await RuleBasedProblemExtractor().extract_problem_data(snapshot)
        if (
            extracted.is_successful
            and extracted.candidate_data is not None
            and (extracted.candidate_data.domain not in _APPROXIMATE_DOMAINS)
        ):
            return None  # an exact template already draws it
        try:
            result = await self.llm.create_structured_completion(
                [
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": source},
                ],
                ConstructionRewrite,
                model=self.model,
                temperature=0.0,
            )
        except AIServiceError:
            # An LLM problem must never fail the visual job: keep the original text.
            logger.warning(
                "construction rewrite failed; keeping original text job_id=%s sequence=%s",
                snapshot.job_id,
                snapshot.sequence,
                exc_info=True,
            )
            return None
        if not result.statements:
            return None
        # The guard is the authority: models often flag drawable=False on a faithful rewrite.
        accepted = accept_rewrite(source, result.statements)
        if accepted is None:
            logger.info(
                "construction rewrite rejected by guard job_id=%s", snapshot.job_id
            )
        return accepted
