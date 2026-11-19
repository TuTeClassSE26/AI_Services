"""Scoped AI insight generator (v2)."""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from datetime import UTC, datetime

from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionMessageParam

from app.schemas.student_insight import (
    AIAssessmentRef,
    AIInsightConstraints,
    AIInsightItem,
    AIInsightRecommendation,
    AIInsightScope,
    AIInsightStatus,
    AIInsightType,
    LLMInsightsOutputRaw,
    ScopedInsightRequest,
    StructuredAIInsightsResponse,
)
from app.services.student_insight_debug import StudentInsightDebugSession
from app.services.student_insight_overview import (
    HIGHLIGHTS_JSON_SCHEMA,
    OVERVIEW_JSON_SCHEMA,
    align_highlight_narratives,
    build_highlights_payload,
    build_overview_payload,
    format_overview_user_content,
    recover_overview_output,
    sentence_has_knowledge_anchor,
    synthesize_highlight_narrative,
    validate_highlights_insight,
)
from app.services.student_insight_overview import (
    validate_insight as validate_overview_insight,
)
from app.services.student_insight_system_prompts import (
    HIGHLIGHTS_SYSTEM_PROMPT,
    KNOWLEDGE_SYSTEM_PROMPT,
    OVERVIEW_SYSTEM_PROMPT,
)

logger = logging.getLogger(__name__)

# Whole-sentence removers (advice / practice closers only — not content bans).
_GENERIC_ADVICE_PHRASES: tuple[str, ...] = (
    "cố gắng hơn",
    "hãy cố gắng",
    "chăm chỉ hơn",
    "cải thiện tốc độ",
    "tập trung hơn",
    "hãy chú ý ôn tập",
    "chú ý ôn tập những nội dung này",
    "để cải thiện kết quả học tập",
    "để cải thiện kết quả",
    "để cải thiện trong thời gian tới",
    "cần được chú ý để cải thiện",
    "cần được chú ý",
    "điều này cho thấy em cần chú ý hơn",
    "em cần chú ý hơn trong quá trình học tập",
    "cần có sự quan tâm hơn",
    "củng cố có trọng tâm",
    "cần được hỗ trợ củng cố",
    "cần được hỗ trợ",
    "đỡ hơn một phần",
    "cần tiếp tục luyện tập",
    "tiếp tục luyện tập",
    "cần luyện tập thêm",
    "luyện tập để cải thiện",
    "cần được theo dõi thêm",
    "cần theo dõi thêm",
    "theo dõi thêm",
    "cần cải thiện hơn nữa",
    "cần cải thiện hơn",
)

# Invented scope/context phrases — scrub in-place; do not drop the whole sentence.
_INVENTED_CONTEXT_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("áp dụng kiến thức vào thực tiễn", "vận dụng kiến thức vào các bài thuộc mức này"),
    ("kiến thức vào thực tiễn", "kiến thức vào các bài thuộc mức này"),
    ("vào thực tiễn tốt hơn", ""),
    ("vào thực tiễn", " vào các bài thuộc mức này"),
    ("các bài toán mới", "các bài thuộc mức này"),
    ("bài toán mới", "bài thuộc mức này"),
)

# Causal / ability inference often glued after a TREND clause.
_CAUSAL_TREND_PHRASES: tuple[str, ...] = (
    "điều này cho thấy",
    "điều này cần được chú ý",
    "điều này cần được theo dõi",
    "điều này có thể ảnh hưởng",
    "ảnh hưởng đến sự tiến bộ",
    "ảnh hưởng đến tiến bộ",
    "cho thấy em cần",
    "cần có sự quan tâm hơn nữa",
    "cần có sự quan tâm hơn",
    "để cải thiện trong thời gian tới",
    "cần được theo dõi thêm",
    "cần theo dõi thêm",
    "theo dõi thêm",
    "dẫn đến kết quả",
    "ảnh hưởng đến khả năng",
    "ảnh hưởng đến",
    "điều này ảnh hưởng",
)

NOT_COMPARABLE_AS_ABILITY = "NOT_COMPARABLE_AS_ABILITY"
INVENT_WEAKNESS = "INVENT_WEAKNESS"
ATTITUDE_FROM_ATTENDANCE = "ATTITUDE_FROM_ATTENDANCE"
SOFTEN_WITH_ATTENDANCE = "SOFTEN_WITH_ATTENDANCE"

# Always forbidden: judging the student's attitude/character.
_LAZINESS_PHRASES: tuple[str, ...] = ("lười", "biếng")

# Forbidden when ATTITUDE_FROM_ATTENDANCE is present (attendance ≠ diligence praise).
_ATTITUDE_PRAISE_PHRASES: tuple[str, ...] = (
    "chăm chỉ",
    "rất chăm chỉ",
    "ý thức tốt",
    "nỗ lực học tập",
)

# Forbidden when SOFTEN_WITH_ATTENDANCE: attendance must not sugarcoat weak academics.
_ATTENDANCE_SOFTEN_PHRASES: tuple[str, ...] = (
    "điều này rất tốt",
    "rất tốt và sẽ giúp",
    "sẽ giúp em nắm vững",
    "đi học đầy đủ, điều này rất tốt",
)

# Forbidden only when NOT_COMPARABLE_AS_ABILITY is in forbiddenClaims.
_ABILITY_PROGRESS_PHRASES: tuple[str, ...] = (
    "tiến bộ vượt bậc",
    "năng lực tiến bộ",
    "tiến bộ rõ rệt",
)

_INVENTED_WEAKNESS_PHRASES: tuple[str, ...] = (
    "cần cải thiện",
    "điểm yếu",
    "chưa vững",
    "còn yếu",
    "khó khăn nổi bật",
)

_NO_WEAKNESS_INTERPRETATION = (
    "Em đang đạt kết quả tốt trên các mục đủ điều kiện đánh giá. "
    "Hiện không phát hiện điểm cần cải thiện đủ điều kiện trong phạm vi đã chọn."
)

_SAFE_INTERPRETATION = "Chưa đủ dữ liệu để đưa ra nhận xét."

_WEAKNESS_TYPES = {AIInsightType.WEAKNESS, AIInsightType.IMPROVEMENT}


def _norm(text: str | None) -> str:
    return unicodedata.normalize("NFC", text or "").casefold()


def _contains_any(text: str | None, phrases: tuple[str, ...] | list[str]) -> bool:
    haystack = _norm(text)
    return any(_norm(p) in haystack for p in phrases if p)


def _strip_attitude_praise(text: str) -> str:
    """Replace diligence/attitude praise with a neutral attendance fact."""
    cleaned = text
    replacements = (
        ("rất chăm chỉ tham gia lớp học", "đi học đầy đủ"),
        ("rất chăm chỉ", "đi học đầy đủ"),
        ("chăm chỉ tham gia lớp học", "đi học đầy đủ"),
        ("chăm chỉ", "đi học đầy đủ"),
        ("ý thức tốt", "đi học đầy đủ"),
        ("nỗ lực học tập", "đi học đầy đủ"),
    )
    for src, dst in replacements:
        cleaned = cleaned.replace(src, dst)
        cleaned = cleaned.replace(src.capitalize(), dst)
    return cleaned


def _strip_attendance_soften(text: str) -> str:
    """Remove clauses that use attendance to sugarcoat weak academics."""
    cleaned = text
    patterns = (
        r"Em đã đi học đầy đủ,?\s*điều này rất tốt và sẽ giúp em nắm vững kiến thức hơn\.?",
        r"đi học đầy đủ,?\s*điều này rất tốt[^.]*\.?",
        r",?\s*điều này rất tốt và sẽ giúp em nắm vững kiến thức hơn\.?",
        r",?\s*điều này rất tốt\.?",
        r",?\s*sẽ giúp em nắm vững kiến thức hơn\.?",
    )
    for pattern in patterns:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _is_performance_assessment(assessment: AIAssessmentRef) -> bool:
    """True for overall performance row — works with canonical or aliased assessment ids."""
    dim = (assessment.dimension or "").upper()
    if dim == "PERFORMANCE":
        return True
    aid = (assessment.assessment_id or "").upper()
    return aid == "PERFORMANCE:OVERALL" or aid.startswith("PERFORMANCE:")


def _strip_causal_trend_tail(text: str) -> str:
    """Drop causal/advice clauses commonly glued after a score-trend observation."""
    cleaned = text
    patterns = (
        r",?\s*điều này cho thấy[^.]*\.?",
        r",?\s*điều này cần được chú ý[^.]*\.?",
        r",?\s*điều này cần được theo dõi[^.]*\.?",
        r",?\s*điều này có thể ảnh hưởng[^.]*\.?",
        r",?\s*cho thấy em cần[^.]*\.?",
        r",?\s*em cần có sự quan tâm hơn nữa[^.]*\.?",
        r",?\s*em cần có sự quan tâm hơn[^.]*\.?",
        r",?\s*để cải thiện trong thời gian tới\.?",
        r",?\s*cần được chú ý để cải thiện[^.]*\.?",
        r",?\s*cần được theo dõi thêm\.?",
        r",?\s*cần theo dõi thêm\.?",
        r",?\s*theo dõi thêm\.?",
        r",?\s*dẫn đến kết quả[^.]*\.?",
    )
    for pattern in patterns:
        cleaned = re.sub(pattern, ".", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\.{2,}", ".", cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _strip_generic_advice_sentences(
    text: str,
    phrases: tuple[str, ...] | None = None,
    *,
    anchors: tuple[str, ...] | list[str] | None = None,
) -> str:
    """Remove bare advice sentences; keep those tied to a knowledge target.

    Returns empty string when every sentence matches — caller must not
    fall back to the original (that would reintroduce forbidden wording).
    """
    if not text.strip():
        return text
    ban = phrases if phrases is not None else _GENERIC_ADVICE_PHRASES
    parts = re.split(r"(?<=[.!?…])\s+", text.strip())
    kept: list[str] = []
    for part in parts:
        if _contains_any(part, ban) and not sentence_has_knowledge_anchor(
            part, anchors
        ):
            continue
        kept.append(part)
    return " ".join(kept).strip()


def _contains_bare_generic_advice(
    text: str,
    phrases: tuple[str, ...] | None = None,
    *,
    anchors: tuple[str, ...] | list[str] | None = None,
) -> bool:
    ban = phrases if phrases is not None else _GENERIC_ADVICE_PHRASES
    parts = re.split(r"(?<=[.!?…])\s+", (text or "").strip())
    for part in parts:
        if _contains_any(part, ban) and not sentence_has_knowledge_anchor(
            part, anchors
        ):
            return True
    return False


def _knowledge_anchors_from_request(
    *,
    allowed_targets: list[str],
    assessments: list[AIAssessmentRef],
) -> tuple[str, ...]:
    out: list[str] = []
    seen: set[str] = set()
    for name in list(allowed_targets) + [
        (a.display_label or "").strip() for a in assessments
    ]:
        text = str(name or "").strip()
        key = text.casefold()
        if len(text) >= 3 and key not in seen:
            seen.add(key)
            out.append(text)
    return tuple(out)


def _scrub_invented_context_phrases(text: str) -> str:
    """Replace invented scope/context phrases without dropping the whole sentence."""
    if not text.strip():
        return text
    cleaned = text
    for src, dst in _INVENTED_CONTEXT_REPLACEMENTS:
        cleaned = re.sub(re.escape(src), dst, cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,!?…])", r"\1", cleaned)
    return cleaned.strip()


def _normalize_insight_type(raw: str | None) -> AIInsightType:
    """Accept single enum; if model returns 'WEAKNESS|TREND', keep the first valid token."""
    token = (raw or "").strip()
    if "|" in token:
        token = token.split("|", 1)[0].strip()
    try:
        return AIInsightType(token)
    except ValueError:
        upper = token.upper()
        for candidate in AIInsightType:
            if candidate.value == upper:
                return candidate
        return AIInsightType.INSUFFICIENT


# Overview must not parrot dashboard KPIs already visible to the teacher.
_KPI_DUMP_PATTERNS: tuple[str, ...] = (
    r"\b\d+(?:[.,]\d+)?\s*/\s*10\b",
    r"\b\d+(?:[.,]\d+)?\s*%",
    r"[Δδ]\s*[+\-]?\s*\d",
    r"biến động",
    r"tỷ lệ\s+\d",
)

# KNOWLEDGE post-checks: no digits/%, no subject name, no internal label codes.
_KNOWLEDGE_DIGIT_RE = re.compile(r"\d+(?:[.,]\d+)?\s*%?|\d+\s*%")
_KNOWLEDGE_SUBJECT_RE = re.compile(
    r"\btoán\s*học\b|(?<![\w])toán(?![\w])", re.IGNORECASE
)
_KNOWLEDGE_LABEL_CODE_RE = re.compile(
    r"\b(?:NEEDS_IMPROVEMENT|PARTIAL|GOOD|INSUFFICIENT|SINGLE_ASSIGNMENT|"
    r"LIMITED_EVIDENCE|PRIMARY_TARGET|EVALUATED)\b"
)
_KNOWLEDGE_ALLOWED_LIMITATIONS = frozenset(
    {
        "SINGLE_ASSIGNMENT",
        "LIMITED_EVIDENCE",
        "BELOW_MIN_QUESTION_COUNT",
        "GENERIC_ADVICE_STRIPPED",
        "KNOWLEDGE_SCRUBBED",
        "SAFE_FALLBACK",
        "FORBIDDEN_WORDING_KEPT",
        "FOCUS_COERCED_STRENGTH",
    }
)


def _looks_like_kpi_dump(text: str | None) -> bool:
    if not text:
        return False
    hits = sum(1 for p in _KPI_DUMP_PATTERNS if re.search(p, text, flags=re.IGNORECASE))
    return hits >= 2


_KNOWLEDGE_CAUTION_FILLER_RE = re.compile(
    r"(?:^|[.!?]\s*)(?:Kết quả này\s+)?(?:ghi nhận\s+)?qua bài đánh giá gần đây"
    r"(?:\s+nên cần theo dõi thêm)?"
    r"|Cần theo dõi thêm(?:\s+trên các bài đánh giá(?:\s+tiếp theo)?)?"
    r"|Kết quả này ghi nhận qua bài đánh giá gần đây"
    r"|cần theo dõi thêm trên các bài đánh giá tiếp theo",
    re.IGNORECASE,
)


def _scrub_knowledge_interpretation(
    text: str,
    *,
    allow_caution: bool = True,
) -> tuple[str, bool]:
    """Strip digits/%, subject name, internal codes; drop caution filler when not needed."""
    if not text:
        return text, False
    original = text.strip()
    scrubbed = _KNOWLEDGE_DIGIT_RE.sub("", text)
    scrubbed = _KNOWLEDGE_SUBJECT_RE.sub("", scrubbed)
    scrubbed = _KNOWLEDGE_LABEL_CODE_RE.sub("", scrubbed)
    if not allow_caution:
        # Remove whole caution sentences / trailing fillers primed by old examples.
        parts = re.split(r"(?<=[.!?])\s+", scrubbed)
        kept: list[str] = []
        for part in parts:
            low = part.casefold()
            if (
                "bài đánh giá gần đây" in low
                or "ghi nhận qua bài" in low
                or "theo dõi thêm" in low
            ):
                continue
            kept.append(part)
        scrubbed = " ".join(kept)
        scrubbed = _KNOWLEDGE_CAUTION_FILLER_RE.sub("", scrubbed)
    scrubbed = re.sub(r"\s{2,}", " ", scrubbed)
    scrubbed = re.sub(r"\s+([,.;:!?])", r"\1", scrubbed)
    scrubbed = scrubbed.strip(" ,;")
    if scrubbed and scrubbed[-1] not in ".!?":
        scrubbed += "."
    return scrubbed, scrubbed != original


def _synthesize_overview_paragraph(
    assessments: list[AIAssessmentRef],
) -> tuple[str, AIInsightType]:
    """Deterministic pedagogical fallback when the model regurgitates KPIs."""
    perf = next((a for a in assessments if (a.dimension or "") == "PERFORMANCE"), None)
    weak = [
        a for a in assessments if (a.label or a.status_label) == "NEEDS_IMPROVEMENT"
    ]
    strong = [a for a in assessments if (a.label or a.status_label) == "GOOD"]
    trend = next((a for a in assessments if (a.dimension or "") == "TREND"), None)

    parts: list[str] = []
    band = (perf.label if perf else "") or ""
    if band == "Kém":
        parts.append(
            "Em đang học còn yếu trong giai đoạn này; kết quả tổng thể chưa đạt yêu cầu cơ bản."
        )
    elif band == "Trung bình":
        parts.append(
            "Em đạt mức còn hạn chế; nhiều phần kiến thức cần được củng cố thêm."
        )
    elif band == "Khá":
        parts.append(
            "Em đạt kết quả khá trong giai đoạn này; vẫn còn một số nội dung cần siết thêm."
        )
    elif band in {"Giỏi", "Xuất sắc"}:
        parts.append("Em đạt kết quả tốt trong giai đoạn này.")
    elif perf and perf.display_label:
        # Avoid pasting technical suffixes from older display labels.
        hint = re.sub(
            r";?\s*chưa có điểm mạnh đủ điều kiện để nêu\.?",
            "",
            perf.display_label,
            flags=re.IGNORECASE,
        )
        hint = re.sub(r"\s*\(mức\s+[^)]+\)", "", hint, flags=re.IGNORECASE)
        parts.append(hint.rstrip(" ;.") + ".")

    if weak:
        names = [a.display_label for a in weak[:2] if a.display_label]
        if names:
            joined = names[0] if len(names) == 1 else f"{names[0]} và {names[1]}"
            parts.append(
                f"Ưu tiên củng cố {joined} — đây là các nội dung còn hổng rõ trong các bài đã chấm."
            )
        insight_type = AIInsightType.WEAKNESS
    elif strong:
        names = [a.display_label for a in strong[:2] if a.display_label]
        if names:
            joined = names[0] if len(names) == 1 else f"{names[0]} và {names[1]}"
            parts.append(f"Em thể hiện phần vững hơn ở {joined}.")
        insight_type = AIInsightType.STRENGTH
    else:
        parts.append(
            "Chưa đủ mục thành thạo đủ điều kiện để khẳng định điểm mạnh hay điểm yếu nổi bật."
        )
        insight_type = AIInsightType.INSUFFICIENT

    if trend and trend.display_label:
        parts.append(trend.display_label.rstrip(".") + ".")
        if insight_type == AIInsightType.INSUFFICIENT:
            insight_type = AIInsightType.TREND

    if weak:
        parts.append(
            "Nên ôn lại phần nền rồi luyện thêm dạng bài tương ứng trước khi sang bài mới."
        )

    text = " ".join(p.strip() for p in parts if p and p.strip())
    return text, insight_type


def _assessment_mentioned_in_text(assessment: AIAssessmentRef, interp: str) -> bool:
    """Match chapter titles and short cognitive labels (nhận biết/thông hiểu/vận dụng)."""
    if not interp:
        return False
    name = _norm(assessment.display_label)
    if not name:
        return False
    if name in interp:
        return True
    # "Chương 3: Căn thức" → also match "căn thức"
    if ":" in name:
        after = name.split(":", 1)[1].strip()
        if len(after) >= 4 and after in interp:
            return True
        before = name.split(":", 1)[0].strip()
        if len(before) >= 8 and before in interp:
            return True
    dim = (assessment.dimension or "").upper()
    if dim == "COGNITIVE" and len(name) >= 4 and name in interp:
        return True
    return False


def _overview_grounding_evidence(
    assessments: list[AIAssessmentRef],
    allowed_evidence: set[str],
    interpretation: str | None,
    existing: list[str] | None = None,
) -> list[str]:
    """Attach evidence for PERFORMANCE + assessments actually cited in the paragraph."""
    ordered: list[str] = []
    seen: set[str] = set()

    def _add(eid: str | None) -> None:
        if not eid or eid in seen:
            return
        if allowed_evidence and eid not in allowed_evidence:
            return
        seen.add(eid)
        ordered.append(eid)

    for eid in existing or []:
        _add(eid)

    interp = _norm(interpretation)

    def _add_assessment(a: AIAssessmentRef) -> None:
        for eid in a.evidence_ids or []:
            _add(eid)
        _add(f"E:{a.assessment_id}")

    # 1) Always PERFORMANCE when present.
    for a in assessments:
        if (a.dimension or "").upper() == "PERFORMANCE":
            _add_assessment(a)

    # 2) Assessments whose names appear in the prose (incl. cognitive short labels).
    for a in assessments:
        if _assessment_mentioned_in_text(a, interp):
            _add_assessment(a)

    # 3) If still thin, add at most one knowledge NEEDS_IMPROVEMENT as grounding.
    if len(ordered) < 2:
        for a in assessments:
            if (a.label or "") == "NEEDS_IMPROVEMENT" and (
                a.dimension or ""
            ).upper() == "KNOWLEDGE":
                _add_assessment(a)
                break

    if not ordered:
        for eid in sorted(allowed_evidence):
            if "ATTENDANCE" in eid or "COMPLETION" in eid:
                continue
            _add(eid)
            if len(ordered) >= 4:
                break

    return ordered[:8]


class StudentInsightGenerator:
    """Call the model for one scoped insight and normalize the raw output."""

    def __init__(self, openai_client: AsyncOpenAI, model: str = "gpt-4o-mini") -> None:
        self._client = openai_client
        self._model = model

    async def generate(
        self, request: ScopedInsightRequest
    ) -> StructuredAIInsightsResponse:
        """Generate the insight for this request, including the safe fallback path."""

        session = StudentInsightDebugSession.maybe_start(request, model=self._model)
        try:
            if not request.assessments:
                result = self._insufficient_response(request, "NO_ASSESSMENTS_PROVIDED")
                if session:
                    session.finish(result)
                return result

            try:
                if request.scope == AIInsightScope.OVERVIEW:
                    result = await self._generate_overview(request)
                elif request.scope == AIInsightScope.HIGHLIGHTS:
                    result = await self._generate_highlights(request)
                else:
                    messages = self._build_messages(request)
                    raw_output = await self._call_llm(messages)
                    validated_insights = self._validate_and_sanitize(
                        raw_output,
                        request.constraints,
                        scope=request.scope,
                        assessments=request.assessments,
                    )
                    if not validated_insights:
                        result = self._insufficient_response(
                            request, "NO_VALID_INSIGHTS"
                        )
                    else:
                        result = self._build_response(
                            request, validated_insights, status=AIInsightStatus.READY
                        )
                if session:
                    session.finish(result)
                return result
            except Exception as exc:
                logger.warning("StudentInsightGenerator failed: %s", exc)
                if request.scope == AIInsightScope.OVERVIEW and request.assessments:
                    result = self._safe_fallback_response(request, str(exc))
                else:
                    result = self._failed_response(request, str(exc))
                if session:
                    session.error = str(exc)
                    session.finish(result)
                return result
        finally:
            if session:
                session.close()

    async def _generate_overview(
        self, request: ScopedInsightRequest
    ) -> StructuredAIInsightsResponse:
        payload = build_overview_payload(request)
        messages = self._build_messages(request, overview_payload=payload)
        last_errors: list[str] = []
        raw_output: LLMInsightsOutputRaw | None = None
        # 1 call + at most 1 retry (scrub first to avoid burning 3× tokens).
        max_attempts = 2

        for attempt in range(max_attempts):
            if attempt > 0 and last_errors:
                messages = list(messages) + [
                    {
                        "role": "user",
                        "content": (
                            "Output lần trước không đạt kiểm tra. Sửa và trả lại đúng JSON schema. "
                            "Chỉ MÔ TẢ thực trạng; cấm 'cần chú ý/cải thiện/ôn tập', 'em nên', 'hãy'. "
                            f"Lỗi: {'; '.join(last_errors)}"
                        ),
                    }
                ]
            raw_output = await self._call_llm(
                messages,
                temperature=0.2,
                response_format=OVERVIEW_JSON_SCHEMA,
            )
            last_errors = validate_overview_insight(raw_output, payload)
            if not last_errors:
                break
            recovered, scrub_errors = recover_overview_output(raw_output, payload)
            if recovered is not None:
                raw_output = recovered
                last_errors = []
                logger.info(
                    "Overview insight recovered by scrub (attempt %s)",
                    attempt + 1,
                )
                break
            last_errors = scrub_errors or last_errors
            logger.info(
                "Overview insight validation failed (attempt %s): %s",
                attempt + 1,
                last_errors,
            )
        else:
            # Keep last LLM paragraph via scrub when possible — do not show fake INSUFFICIENT.
            if raw_output and raw_output.insights:
                recovered, _ = recover_overview_output(raw_output, payload)
                use = recovered or raw_output
                validated = self._validate_and_sanitize(
                    use,
                    request.constraints,
                    scope=request.scope,
                    assessments=request.assessments,
                )
                validated = self._collapse_overview_to_single_paragraph(validated)
                if validated:
                    if "AUTO_SCRUBBED" not in validated[0].limitations:
                        validated[0].limitations = list(validated[0].limitations) + [
                            "VALIDATION_RELAXED"
                        ]
                    return self._build_response(
                        request, validated, status=AIInsightStatus.SAFE_FALLBACK
                    )
            return self._safe_fallback_response(
                request,
                "OVERVIEW_VALIDATION_FAILED:" + ";".join(last_errors[:6]),
            )

        assert raw_output is not None
        validated_insights = self._validate_and_sanitize(
            raw_output,
            request.constraints,
            scope=request.scope,
            assessments=request.assessments,
        )
        validated_insights = self._collapse_overview_to_single_paragraph(
            validated_insights
        )
        if not validated_insights:
            return self._safe_fallback_response(request, "NO_VALID_INSIGHTS")
        return self._build_response(
            request, validated_insights, status=AIInsightStatus.READY
        )

    async def _generate_highlights(
        self, request: ScopedInsightRequest
    ) -> StructuredAIInsightsResponse:
        payload = build_highlights_payload(request)
        messages = self._build_messages(request, highlights_payload=payload)
        raw_output = await self._call_llm(
            messages,
            temperature=0.2,
            response_format=HIGHLIGHTS_JSON_SCHEMA,
        )
        raw_output = align_highlight_narratives(raw_output, payload)
        errors = validate_highlights_insight(raw_output, payload)
        if errors:
            logger.info("Highlights validation issues (align applied): %s", errors)
            raw_output = align_highlight_narratives(raw_output, payload)

        if not raw_output.insights:
            return self._highlights_fallback_response(request, "NO_HIGHLIGHT_INSIGHT")

        item = raw_output.insights[0]
        strength = item.normalized_narrative("strength")
        weakness = item.normalized_narrative("weakness")
        if not strength and not weakness:
            insight_type = AIInsightType.INSUFFICIENT
            interpretation = "Chưa có đủ điểm mạnh hoặc điểm cần cải thiện để nhận xét."
        elif weakness and not strength:
            insight_type = AIInsightType.WEAKNESS
            interpretation = "Đã tổng hợp nhận xét các mục cần cải thiện."
        else:
            insight_type = AIInsightType.STRENGTH
            interpretation = "Đã tổng hợp nhận xét điểm mạnh và điểm cần cải thiện."

        insight = AIInsightItem(
            insight_id=item.insight_id or "INS-1",
            assessment_ref=None,
            type=insight_type,
            interpretation=interpretation,
            explanation=None,
            evidence_ids=[],
            recommendation=None,
            limitations=[],
            strength_narrative=strength or None,
            weakness_narrative=weakness or None,
        )
        return self._build_response(request, [insight], status=AIInsightStatus.READY)

    def _highlights_fallback_response(
        self, request: ScopedInsightRequest, reason: str
    ) -> StructuredAIInsightsResponse:
        def _rows_as_dicts(rows: list) -> list[dict]:
            out: list[dict] = []
            for row in rows or []:
                if isinstance(row, dict):
                    out.append(row)
                    continue
                out.append(
                    {
                        "assessmentId": getattr(row, "assessment_id", None)
                        or getattr(row, "assessmentId", None),
                        "targetRef": getattr(row, "target_ref", None)
                        or getattr(row, "targetRef", None),
                        "displayName": getattr(row, "display_name", None)
                        or getattr(row, "displayName", None),
                        "dimension": getattr(row, "dimension", None),
                    }
                )
            return out

        strength = synthesize_highlight_narrative(
            _rows_as_dicts(request.constraints.ui_strengths), kind="strength"
        )
        weakness = synthesize_highlight_narrative(
            _rows_as_dicts(request.constraints.ui_weaknesses), kind="weakness"
        )
        insight = AIInsightItem(
            insight_id="INS-FALLBACK",
            assessment_ref=None,
            type=(
                AIInsightType.WEAKNESS
                if weakness and not strength
                else AIInsightType.STRENGTH
            ),
            interpretation="Đã tạo nhận xét điểm mạnh/yếu (fallback).",
            explanation=None,
            evidence_ids=[],
            recommendation=None,
            limitations=["SAFE_FALLBACK", reason[:120]],
            strength_narrative=strength or None,
            weakness_narrative=weakness or None,
        )
        return self._build_response(
            request, [insight], AIInsightStatus.SAFE_FALLBACK, fallback_reason=reason
        )

    def _build_messages(
        self,
        request: ScopedInsightRequest,
        *,
        overview_payload: dict | None = None,
        highlights_payload: dict | None = None,
    ) -> list[ChatCompletionMessageParam]:
        # Exact system text per scope (no base concat / fewshot append).
        if request.scope == AIInsightScope.OVERVIEW:
            system_content = OVERVIEW_SYSTEM_PROMPT.strip()
        elif request.scope == AIInsightScope.KNOWLEDGE:
            system_content = KNOWLEDGE_SYSTEM_PROMPT.strip()
        elif request.scope == AIInsightScope.HIGHLIGHTS:
            system_content = HIGHLIGHTS_SYSTEM_PROMPT.strip()
        else:
            system_content = OVERVIEW_SYSTEM_PROMPT.strip()
        if request.scope == AIInsightScope.OVERVIEW:
            payload = (
                overview_payload
                if overview_payload is not None
                else build_overview_payload(request)
            )
            user_content = format_overview_user_content(payload)
        elif request.scope == AIInsightScope.HIGHLIGHTS:
            payload = (
                highlights_payload
                if highlights_payload is not None
                else build_highlights_payload(request)
            )
            user_content = (
                "Hồ sơ điểm mạnh / điểm cần cải thiện (Backend). "
                "Viết strengthNarrative và weaknessNarrative theo system prompt.\n\n"
                + json.dumps(payload, ensure_ascii=False)
                + '\n\nJSON: {"insights":[{"insightId":"INS-1","type":"STRENGTH",'
                '"interpretation":"...","explanation":null,"recommendation":null,'
                '"evidenceIds":[],"limitations":[],'
                '"strengthNarrative":"...","weaknessNarrative":"..."}]}'
            )
        elif request.scope == AIInsightScope.KNOWLEDGE:
            user_content = self._build_knowledge_user_content(request)
        else:
            user_content = self._build_detailed_user_content(request)
        return [
            {"role": "system", "content": system_content},
            {"role": "user", "content": user_content},
        ]

    def _build_overview_user_content(self, request: ScopedInsightRequest) -> str:
        """Compact OVERVIEW user pack (delegates to student_insight_overview)."""
        return format_overview_user_content(build_overview_payload(request))

    def _build_knowledge_user_content(self, request: ScopedInsightRequest) -> str:
        """Tree-slice pack for KNOWLEDGE — no rates/%; schema hint without priming E1."""
        ctx = request.context
        knowledge_rows = [
            a for a in request.assessments if (a.dimension or "").upper() != "ERROR"
        ]
        error_rows = [
            a
            for a in request.assessments
            if (a.dimension or "").upper() == "ERROR"
            and (a.status or "").upper() == "EVALUATED"
        ]

        def _code_after(codes: list[str], prefix: str) -> str | None:
            for c in codes or []:
                if c.startswith(prefix):
                    return c[len(prefix) :]
            return None

        def _node_dict(a: AIAssessmentRef) -> dict:
            codes = list(a.reason_codes or [])
            lims = [
                lim
                for lim in (a.limitations or [])
                if not lim.startswith("evidenceConfidence:")
            ]
            level = _code_after(codes, "TREE_LEVEL:") or ""
            if not level:
                aid = a.assessment_id or ""
                if aid.startswith("CHAPTER:"):
                    level = "CHAPTER"
                elif aid.startswith("LESSON:"):
                    level = "LESSON"
                elif aid.startswith("KNOWLEDGE:"):
                    level = "KNOWLEDGE"
            vs = _code_after(codes, "VS_TARGET:")
            enough = _code_after(codes, "ENOUGH_DATA:")
            role = _code_after(codes, "TREE_ROLE:")
            is_target = (
                "PRIMARY_TARGET" in codes
                or role == "TARGET"
                or "TREE_ROLE:TARGET" in codes
            )
            name = (a.display_label or a.assessment_id or "").strip()
            # Strip mastery suffix if present.
            for suffix in (
                ": Tốt",
                ": Cần cải thiện",
                ": Một phần",
                ": Chưa đủ dữ liệu",
            ):
                if name.endswith(suffix):
                    name = name[: -len(suffix)].strip()
                    break
            # Prefer TREE_NODE_REF (survives A1 alias); fall back to LESSON:key / targetRef.
            node_ref = _code_after(codes, "TREE_NODE_REF:")
            if not node_ref:
                aid = a.assessment_id or ""
                if ":" in aid and not aid.startswith("A"):
                    node_ref = aid.split(":", 1)[-1]
                else:
                    node_ref = request.target_ref or aid
            row: dict = {
                "nodeRef": node_ref,
                "level": level or "KNOWLEDGE",
                "name": name,
                "isTarget": is_target,
                "status": a.status or a.status_label,
                "label": a.label or a.status_label,
                "limitations": lims[:6],
                "enoughData": (enough or "true").lower() != "false",
                "evidenceIds": list(a.evidence_ids or [])[:5],
                "children": [],
            }
            if role:
                row["_role"] = role
            if vs and vs != "PARENT":
                row["vsTarget"] = vs
            return row

        nodes = [_node_dict(a) for a in knowledge_rows]
        by_ref = {n["nodeRef"]: n for n in nodes}
        target_node = next((n for n in nodes if n.get("isTarget")), None)
        if target_node is None and request.target_ref:
            target_node = by_ref.get(request.target_ref) or (
                nodes[0] if nodes else None
            )
            if target_node is not None:
                target_node["isTarget"] = True

        parent_ctx = None
        for n in nodes:
            if n.get("_role") == "PARENT":
                parent_ctx = {
                    "nodeRef": n["nodeRef"],
                    "level": n["level"],
                    "name": n["name"],
                    "label": n["label"],
                }
                break
        if parent_ctx is None and target_node is not None:
            for n in sorted(nodes, key=lambda x: len(x["nodeRef"]), reverse=True):
                if n is target_node or n.get("isTarget"):
                    continue
                if target_node["nodeRef"].startswith(n["nodeRef"] + "."):
                    parent_ctx = {
                        "nodeRef": n["nodeRef"],
                        "level": n["level"],
                        "name": n["name"],
                        "label": n["label"],
                    }
                    break

        # Nest only under target (exclude parent node from tree).
        tree_nodes = [
            n
            for n in nodes
            if n.get("isTarget")
            or (
                target_node is not None
                and n["nodeRef"].startswith(target_node["nodeRef"] + ".")
            )
        ]
        for node in sorted(tree_nodes, key=lambda n: len(n["nodeRef"])):
            if node.get("isTarget"):
                continue
            parent = None
            best_len = -1
            for cand in tree_nodes:
                if cand["nodeRef"] == node["nodeRef"]:
                    continue
                if (
                    node["nodeRef"].startswith(cand["nodeRef"] + ".")
                    and len(cand["nodeRef"]) > best_len
                ):
                    parent = cand
                    best_len = len(cand["nodeRef"])
            if parent is not None:
                parent["children"].append(node)

        tree = target_node
        if tree is None and tree_nodes:
            tree = tree_nodes[0]

        def _strip_internal(node: dict | None) -> dict | None:
            if node is None:
                return None
            out = {k: v for k, v in node.items() if not k.startswith("_")}
            out["children"] = [_strip_internal(c) for c in (node.get("children") or [])]
            return out

        tree = _strip_internal(tree)
        target_level = (tree or {}).get("level") or "KNOWLEDGE"
        target_label = str((tree or {}).get("label") or "").upper()
        if target_label == "GOOD":
            focus = "STRENGTH"
        elif target_label == "NEEDS_IMPROVEMENT":
            focus = "WEAKNESS"
        elif target_label == "PARTIAL":
            focus = "MIXED"
        else:
            focus = "MIXED"

        # Map evidenceId → nodeRef via assessments (after alias, ids are E1/E6…).
        evidence_to_node: dict[str, str] = {}
        for a, node in zip(knowledge_rows, nodes, strict=False):
            for eid in a.evidence_ids or []:
                evidence_to_node[eid] = node["nodeRef"]
        for a in error_rows:
            for eid in a.evidence_ids or []:
                evidence_to_node.setdefault(eid, "ERROR")

        evidence_block = []
        for e in request.evidence[:30]:
            # Aggregate-per-node only (no question UUIDs / rates). summary ≈ node name.
            # When focusing on a strength, drop global ERROR evidence so it cannot dominate.
            if focus == "STRENGTH" and (e.type or "").upper() in {
                "ERROR",
                "ERROR_RESULT",
            }:
                continue
            row_e: dict = {
                "id": e.evidence_id,
                "type": e.type,
                "summary": e.summary,
            }
            node_for_e = evidence_to_node.get(e.evidence_id)
            if node_for_e:
                row_e["nodeRef"] = node_for_e
            evidence_block.append(row_e)

        # Global verified errors bias STRENGTH drill-downs — omit them for GOOD targets.
        confirmed_errors = []
        if focus != "STRENGTH":
            confirmed_errors = [
                {
                    "id": a.assessment_id,
                    "name": (a.display_label or a.assessment_id).strip(),
                    "label": a.label or a.status_label,
                    "evidenceIds": list(a.evidence_ids or [])[:5],
                }
                for a in error_rows
            ]

        constraints = request.constraints
        allowed_set = set(constraints.allowed_evidence_ids or [])
        allowed_evidence = [
            e["id"]
            for e in evidence_block
            if not allowed_set or e.get("id") in allowed_set
        ]
        if not allowed_evidence:
            allowed_evidence = [e["id"] for e in evidence_block if e.get("id")]

        writing_rules = [
            "Đúng 1 insight.",
            "evidenceIds không rỗng trừ khi type=INSUFFICIENT.",
            "Chỉ dùng nhãn và vsTarget; không dùng số liệu.",
        ]
        if focus == "STRENGTH":
            writing_rules.append(
                "focus=STRENGTH: type phải là STRENGTH; câu đầu khẳng định điểm mạnh của node đích."
            )
        elif focus == "WEAKNESS":
            writing_rules.append(
                "focus=WEAKNESS: type phải là WEAKNESS; nêu chỗ còn khó của node đích."
            )

        payload = {
            "context": {
                "scope": "KNOWLEDGE",
                "targetRef": request.target_ref,
                "targetLevel": target_level,
                "focus": focus,
                "locale": (ctx.locale if ctx else None) or "vi-VN",
                "assessmentPolicyVersion": (ctx.policy_version if ctx else None)
                or request.policy_version,
            },
            "parent": parent_ctx,
            "tree": tree,
            "confirmedErrors": confirmed_errors,
            "evidence": evidence_block,
            "constraints": {
                "allowedEvidenceIds": allowed_evidence,
                "allowedRecommendationTargets": list(
                    constraints.allowed_recommendation_targets
                )[:5],
                # forbiddenClaims omitted: universal bans live in system prompt;
                # conditional codes stay on request for post-validate only.
                "language": "vi",
            },
            "writingRules": writing_rules,
        }
        return (
            "Hồ sơ đánh giá (Backend). Viết interpretation theo system prompt.\n\n"
            f"{json.dumps(payload, ensure_ascii=False, indent=2)}\n\n"
            "Trả về JSON theo schema trong system prompt."
        )

    def _build_scoped_user_content(self, request: ScopedInsightRequest) -> str:
        """§6.3 JSON pack for COGNITIVE drill-down scopes."""
        ctx = request.context
        assessments_block = []
        for a in request.assessments:
            lims = [
                lim
                for lim in (a.limitations or [])
                if not lim.startswith(
                    (
                        "COGNITIVE_SIBLING:",
                        "COGNITIVE_ORDER_STRONG_TO_WEAK:",
                        "COGNITIVE_STRONGEST:",
                        "COGNITIVE_WEAKEST:",
                        "ALLOW_RELATIVE_COMPARE:",
                    )
                )
            ]
            assessments_block.append(
                {
                    "id": a.assessment_id,
                    "name": (a.display_label or a.assessment_id).strip(),
                    "dimension": a.dimension,
                    "status": a.status or a.status_label,
                    "label": a.label or a.status_label,
                    "reasonCodes": list(a.reason_codes or [])[:8],
                    "limitations": lims[:6],
                    "evidenceIds": list(a.evidence_ids or [])[:5],
                }
            )

        evidence_block = []
        for e in request.evidence[:30]:
            row: dict = {
                "id": e.evidence_id,
                "type": e.type,
                "summary": e.summary,
            }
            if e.achievement_rate is not None:
                row["achievementRate"] = round(float(e.achievement_rate), 3)
            if e.question_count is not None:
                row["questionCount"] = e.question_count
            if e.assignment_count is not None:
                row["assignmentCount"] = e.assignment_count
            evidence_block.append(row)

        constraints = request.constraints
        writing_rules = [
            "Đúng 1 insight; evidenceIds không rỗng.",
            "Không KPI; chỉ dùng whitelist targets/refs.",
            "Chỉ nhận xét PRIMARY_TARGET/targetRef; comparisonContext không thành insight riêng.",
        ]

        payload: dict = {
            "context": {
                "scope": request.scope.value,
                "targetRef": request.target_ref,
                "locale": (ctx.locale if ctx else None) or "vi-VN",
                "assessmentPolicyVersion": (ctx.policy_version if ctx else None)
                or request.policy_version,
            },
            "assessments": assessments_block,
            "evidence": evidence_block,
            "constraints": {
                "allowedAssessmentRefs": list(constraints.allowed_assessment_refs),
                "allowedEvidenceIds": list(constraints.allowed_evidence_ids),
                "allowedRecommendationTargets": list(
                    constraints.allowed_recommendation_targets
                )[:5],
                "allowNewLabels": False,
                "language": "vi",
            },
            "writingRules": writing_rules,
        }
        comparison = self._build_cognitive_comparison_context(request.assessments)
        if comparison:
            payload["comparisonContext"] = comparison
        return (
            "Hồ sơ đánh giá (Backend) cho scope "
            f"{request.scope.value}. Viết interpretation theo system prompt.\n\n"
            f"{json.dumps(payload, ensure_ascii=False, indent=2)}\n\n"
            'JSON: {"insights":[{"insightId":"INS-1","type":"WEAKNESS",'
            '"interpretation":"...","explanation":null,"recommendation":null,'
            '"evidenceIds":["E1"],"limitations":[]}]}'
        )

    @staticmethod
    def _build_overview_situation_summary(
        assessments: list[AIAssessmentRef],
    ) -> dict | None:
        """Pedagogical brief for OVERVIEW (delegates to student_insight_overview)."""
        from app.services.student_insight_overview import (
            build_overview_situation_summary,
        )

        return build_overview_situation_summary(assessments)

    def _build_detailed_user_content(self, request: ScopedInsightRequest) -> str:
        assessments_text = "\n".join(
            f"- {a.assessment_id}: {a.display_label}"
            + (f" dim={a.dimension}" if a.dimension else "")
            + (
                f" label={a.label or a.status_label}"
                if (a.label or a.status_label)
                else ""
            )
            + (
                f" rate={a.achievement_rate:.0%}"
                if a.achievement_rate is not None
                else ""
            )
            for a in request.assessments
        )

        evidence_lines: list[str] = []
        for e in request.evidence[:20]:
            bits = [f"- {e.evidence_id} ({e.type}): {e.summary}"]
            if e.achievement_rate is not None:
                bits.append(f"rate={e.achievement_rate:.0%}")
            if e.question_count is not None:
                bits.append(f"questions={e.question_count}")
            evidence_lines.append(" ".join(bits))
        evidence_text = (
            "\n".join(evidence_lines)
            if evidence_lines
            else "Không có bằng chứng chi tiết."
        )

        constraints = request.constraints
        return f"""
Dữ liệu đánh giá (scope={request.scope.value}):
ASSESSMENTS:
{assessments_text}

BẰNG CHỨNG:
{evidence_text}

RÀNG BUỘC:
- targetRef: {request.target_ref or "Không có"}
- allowedAssessmentRefs: {", ".join(constraints.allowed_assessment_refs) or "Không có"}
- allowedEvidenceIds: {", ".join(constraints.allowed_evidence_ids) or "Không có"}
- allowedRecommendationTargets: {", ".join(constraints.allowed_recommendation_targets) or "Không có"}
- recommendation là object {{"targetRef","text"}} hoặc null.
- Trả về JSON với field "insights".
"""

    async def _call_llm(
        self,
        messages: list[ChatCompletionMessageParam],
        *,
        temperature: float = 0.3,
        response_format: dict | None = None,
    ) -> LLMInsightsOutputRaw:
        # gpt-6.1-sol / gpt-5* reasoning: omit temperature; use max_completion_tokens.
        from app.clients.openai_client import (
            _completion_kwargs,
            _model_accepts_temperature,
            _resolve_reasoning_effort,
            meter_usage,
            usage_from_response,
        )

        fmt = (
            response_format if response_format is not None else {"type": "json_object"}
        )
        kwargs = _completion_kwargs(
            model=self._model,
            temperature=temperature,
            messages=messages,
            response_format=fmt,
            reasoning_effort=_resolve_reasoning_effort(self._model),
        )
        if _model_accepts_temperature(self._model):
            kwargs["max_tokens"] = 1500
        else:
            kwargs["max_completion_tokens"] = 2500

        debug = StudentInsightDebugSession.current()
        try:
            try:
                response = await self._client.chat.completions.create(**kwargs)
            except Exception:
                # Some models reject json_schema; fall back to json_object once.
                if fmt.get("type") == "json_schema":
                    kwargs["response_format"] = {"type": "json_object"}
                    response = await self._client.chat.completions.create(**kwargs)
                else:
                    raise
            usage = usage_from_response(response)
            meter_usage(self._model, usage)
            content = response.choices[0].message.content or "{}"
            raw_data = json.loads(content)
            parsed = LLMInsightsOutputRaw.model_validate(raw_data)
            if debug:
                debug.record_llm_turn(
                    messages=list(messages),
                    raw_output=parsed,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    cached_tokens=usage.cached_tokens,
                    reasoning_tokens=usage.reasoning_tokens,
                )
            return parsed
        except Exception as exc:
            if debug:
                debug.record_llm_turn(
                    messages=list(messages),
                    raw_output=None,
                    error=str(exc),
                )
            raise

    def _validate_and_sanitize(
        self,
        raw: LLMInsightsOutputRaw,
        constraints: AIInsightConstraints,
        *,
        scope: AIInsightScope | None = None,
        assessments: list[AIAssessmentRef] | None = None,
    ) -> list[AIInsightItem]:
        validated: list[AIInsightItem] = []
        allowed_refs = set(constraints.allowed_assessment_refs)
        allowed_evidence = set(constraints.allowed_evidence_ids)
        allowed_targets = [t for t in constraints.allowed_recommendation_targets if t]
        ability_forbidden = NOT_COMPARABLE_AS_ABILITY in constraints.forbidden_claims
        invent_weakness_blocked = INVENT_WEAKNESS in constraints.forbidden_claims
        attitude_from_attendance_blocked = (
            ATTITUDE_FROM_ATTENDANCE in constraints.forbidden_claims
        )
        soften_with_attendance_blocked = (
            SOFTEN_WITH_ATTENDANCE in constraints.forbidden_claims
        )
        is_overview = scope == AIInsightScope.OVERVIEW
        is_knowledge = scope == AIInsightScope.KNOWLEDGE
        assessment_list = assessments or []

        for item in raw.insights:
            # Foreign assessment refs are dropped entirely.
            if (
                item.assessment_ref
                and allowed_refs
                and item.assessment_ref not in allowed_refs
            ):
                continue

            # Evidence ids restricted to the whitelist.
            filtered_evidence = [
                eid
                for eid in item.evidence_ids
                if not allowed_evidence or eid in allowed_evidence
            ]

            insight_type = _normalize_insight_type(item.type)

            interpretation = item.interpretation
            explanation = (item.explanation or "").strip() or None
            limitations = list(item.limitations or [])
            # KNOWLEDGE: recommendation always null (hint may sit inside interpretation).
            recommendation = None if is_knowledge else item.normalized_recommendation()
            if recommendation is not None:
                if not (recommendation.text or "").strip():
                    recommendation = None
                elif recommendation.target_ref and allowed_targets:
                    if recommendation.target_ref not in allowed_targets:
                        # Keep advice text; drop unknown targetRef rather than discarding field.
                        recommendation = AIInsightRecommendation(
                            targetRef="", text=recommendation.text
                        )
                elif (
                    not is_overview
                    and recommendation.text
                    and allowed_targets
                    and not recommendation.target_ref
                ):
                    if not _contains_any(recommendation.text, allowed_targets):
                        recommendation = None

            # Block inventing weakness when BE marked INVENT_WEAKNESS.
            if invent_weakness_blocked and (
                insight_type in _WEAKNESS_TYPES
                or _contains_any(interpretation, _INVENTED_WEAKNESS_PHRASES)
            ):
                insight_type = AIInsightType.STRENGTH
                interpretation = _NO_WEAKNESS_INTERPRETATION
                explanation = None
                recommendation = None
                limitations = ["NO_ELIGIBLE_WEAKNESS"]

            # Soft-rewrite attendance attitude praise instead of discarding the whole insight.
            if attitude_from_attendance_blocked and _contains_any(
                interpretation, _ATTITUDE_PRAISE_PHRASES
            ):
                interpretation = _strip_attitude_praise(interpretation)
            if soften_with_attendance_blocked and _contains_any(
                interpretation, _ATTENDANCE_SOFTEN_PHRASES
            ):
                interpretation = _strip_attendance_soften(interpretation)
            if _contains_any(interpretation, _CAUSAL_TREND_PHRASES):
                interpretation = _strip_causal_trend_tail(interpretation)
                if "CAUSAL_TREND_STRIPPED" not in limitations:
                    limitations = [*limitations, "CAUSAL_TREND_STRIPPED"]
            invented_src = tuple(src for src, _ in _INVENTED_CONTEXT_REPLACEMENTS)
            knowledge_anchors = _knowledge_anchors_from_request(
                allowed_targets=allowed_targets,
                assessments=assessment_list,
            )
            if is_overview:
                # Drop bare advice only; keep advice that names a knowledge target.
                if _contains_bare_generic_advice(
                    interpretation,
                    _GENERIC_ADVICE_PHRASES,
                    anchors=knowledge_anchors,
                ):
                    stripped = _strip_generic_advice_sentences(
                        interpretation,
                        phrases=_GENERIC_ADVICE_PHRASES,
                        anchors=knowledge_anchors,
                    )
                    if stripped != interpretation:
                        if stripped:
                            interpretation = stripped
                        if "GENERIC_ADVICE_STRIPPED" not in limitations:
                            limitations = [*limitations, "GENERIC_ADVICE_STRIPPED"]
                scrubbed = _scrub_invented_context_phrases(interpretation)
                if scrubbed != interpretation:
                    interpretation = scrubbed
                    if "INVENTED_CONTEXT_SCRUBBED" not in limitations:
                        limitations = [*limitations, "INVENTED_CONTEXT_SCRUBBED"]

            if is_knowledge:
                target_a = next(
                    (
                        a
                        for a in assessment_list
                        if "PRIMARY_TARGET" in (a.reason_codes or [])
                        or "TREE_ROLE:TARGET" in (a.reason_codes or [])
                    ),
                    None,
                )
                target_lims = {
                    lim.upper()
                    for lim in ((target_a.limitations if target_a else None) or [])
                }
                target_enough = True
                if target_a is not None:
                    for code in target_a.reason_codes or []:
                        if code.startswith("ENOUGH_DATA:"):
                            target_enough = code.split(":", 1)[-1].lower() != "false"
                            break
                allow_caution = (not target_enough) or bool(
                    target_lims
                    & {
                        "SINGLE_ASSIGNMENT",
                        "LIMITED_EVIDENCE",
                        "BELOW_MIN_QUESTION_COUNT",
                    }
                )
                scrubbed_k, changed = _scrub_knowledge_interpretation(
                    interpretation, allow_caution=allow_caution
                )
                if changed and scrubbed_k:
                    interpretation = scrubbed_k
                    if "KNOWLEDGE_SCRUBBED" not in limitations:
                        limitations = [*limitations, "KNOWLEDGE_SCRUBBED"]
                explanation = None
                # Keep only Backend limitation codes (+ scrub flags).
                backend_lims = {
                    lim
                    for a in assessment_list
                    for lim in (a.limitations or [])
                    if not lim.startswith("evidenceConfidence:")
                }
                limitations = [
                    lim
                    for lim in limitations
                    if lim in backend_lims or lim in _KNOWLEDGE_ALLOWED_LIMITATIONS
                ]
                # Target GOOD must not be reported as WEAKNESS (common model bias).
                target_label = (
                    (target_a.label or target_a.status_label or "") if target_a else ""
                ).upper()
                if (
                    target_label == "GOOD"
                    and insight_type == AIInsightType.WEAKNESS
                    and interpretation.strip()
                ):
                    insight_type = AIInsightType.STRENGTH
                    if "FOCUS_COERCED_STRENGTH" not in limitations:
                        limitations = [*limitations, "FOCUS_COERCED_STRENGTH"]

            # Status checks stay on interpretation(+explanation).
            status_blob = " ".join(t for t in (interpretation, explanation) if t)
            kpi_dump = is_overview and _looks_like_kpi_dump(interpretation)
            forbidden_hit = (
                _contains_any(status_blob, _LAZINESS_PHRASES)
                or (
                    ability_forbidden
                    and _contains_any(status_blob, _ABILITY_PROGRESS_PHRASES)
                )
                or (
                    is_overview
                    and _contains_bare_generic_advice(
                        interpretation,
                        _GENERIC_ADVICE_PHRASES,
                        anchors=knowledge_anchors,
                    )
                )
                or (is_overview and _contains_any(interpretation, invented_src))
                or (
                    is_overview and _contains_any(interpretation, _CAUSAL_TREND_PHRASES)
                )
                or (
                    attitude_from_attendance_blocked
                    and _contains_any(interpretation, _ATTITUDE_PRAISE_PHRASES)
                )
                or (
                    soften_with_attendance_blocked
                    and _contains_any(interpretation, _ATTENDANCE_SOFTEN_PHRASES)
                )
            )

            missing_evidence = (
                insight_type != AIInsightType.INSUFFICIENT
                and not filtered_evidence
                and not is_overview
            )

            if kpi_dump and assessment_list:
                interpretation, insight_type = _synthesize_overview_paragraph(
                    assessment_list
                )
                explanation = None
                recommendation = None
                limitations = ["KPI_DUMP_REWRITTEN"]
                filtered_evidence = _overview_grounding_evidence(
                    assessment_list, allowed_evidence, interpretation
                )
            elif missing_evidence:
                insight_type = AIInsightType.INSUFFICIENT
                interpretation = _SAFE_INTERPRETATION
                explanation = "NO_VALID_EVIDENCE"
                filtered_evidence = []
                recommendation = None
                limitations = []
            elif forbidden_hit and is_overview:
                # Prefer stripped text above; leftover hits are flagged but still shown.
                if "FORBIDDEN_WORDING_KEPT" not in limitations:
                    limitations = [*limitations, "FORBIDDEN_WORDING_KEPT"]
                explanation = None
                recommendation = None
            elif forbidden_hit:
                insight_type = AIInsightType.INSUFFICIENT
                interpretation = _SAFE_INTERPRETATION
                explanation = "FORBIDDEN_WORDING"
                filtered_evidence = []
                recommendation = None
                limitations = []

            # Overview: attach a stable assessmentRef when model omitted it.
            assessment_ref = item.assessment_ref
            if is_overview and not assessment_ref and allowed_refs:
                assessment_ref = next(
                    (
                        a.assessment_id
                        for a in assessment_list
                        if (a.dimension or "") != "PERFORMANCE"
                        and (a.label or "") == "NEEDS_IMPROVEMENT"
                    ),
                    next(iter(sorted(allowed_refs))),
                )

            # Overview must carry evidence for cited / priority assessments — never leave [].
            if (
                is_overview
                and insight_type != AIInsightType.INSUFFICIENT
                and allowed_evidence
            ):
                filtered_evidence = _overview_grounding_evidence(
                    assessment_list, allowed_evidence, interpretation, filtered_evidence
                )

            # Normalize IMPROVEMENT → WEAKNESS for downstream FE that expects WEAKNESS.
            if insight_type == AIInsightType.IMPROVEMENT:
                insight_type = AIInsightType.WEAKNESS

            strength_narrative = None
            weakness_narrative = None
            if scope == AIInsightScope.HIGHLIGHTS:
                strength_narrative = (
                    item.normalized_narrative("strength")
                    if hasattr(item, "normalized_narrative")
                    else str(getattr(item, "strength_narrative", None) or "").strip()
                ) or None
                weakness_narrative = (
                    item.normalized_narrative("weakness")
                    if hasattr(item, "normalized_narrative")
                    else str(getattr(item, "weakness_narrative", None) or "").strip()
                ) or None
            validated.append(
                AIInsightItem(
                    insight_id=item.insight_id,
                    assessment_ref=assessment_ref,
                    type=insight_type,
                    interpretation=interpretation,
                    explanation=explanation,
                    evidence_ids=filtered_evidence,
                    recommendation=recommendation,
                    limitations=limitations,
                    strength_narrative=strength_narrative,
                    weakness_narrative=weakness_narrative,
                )
            )

        return validated

    @staticmethod
    def _build_cognitive_comparison_context(
        assessments: list[AIAssessmentRef],
    ) -> dict | None:
        primary = next(
            (
                a
                for a in assessments
                if any(
                    (c or "").upper() == "PRIMARY_TARGET"
                    for c in (a.reason_codes or [])
                )
            ),
            assessments[0] if assessments else None,
        )
        if primary is None:
            return None
        lims = list(primary.limitations or [])

        def _after(prefix: str) -> str | None:
            for lim in lims:
                if lim.startswith(prefix):
                    return lim[len(prefix) :]
            return None

        allow = (_after("ALLOW_RELATIVE_COMPARE:") or "").lower() == "true"
        siblings: list[dict[str, str]] = []
        for lim in lims:
            if not lim.startswith("COGNITIVE_SIBLING:"):
                continue
            rest = lim[len("COGNITIVE_SIBLING:") :]
            if ":" not in rest:
                continue
            name, label = rest.rsplit(":", 1)
            siblings.append({"name": name.strip(), "label": label.strip()})
        order_raw = _after("COGNITIVE_ORDER_STRONG_TO_WEAK:") or ""
        order = [p.strip() for p in order_raw.split("|") if p.strip()]
        return {
            "allowRelativeCompare": allow,
            "targetName": (
                primary.display_label or primary.assessment_id or ""
            ).strip(),
            "targetLabel": primary.label or primary.status_label,
            "relativeStrongest": _after("COGNITIVE_STRONGEST:"),
            "relativeWeakest": _after("COGNITIVE_WEAKEST:"),
            "orderStrongToWeak": order,
            "siblings": siblings,
            "note": (
                "Chỉ được dùng tối đa 1 vế so sánh tương đối; "
                "không tạo insight riêng cho siblings."
                if allow
                else "Không dùng siblings để viết insight riêng."
            ),
        }

    @classmethod
    def _collapse_cognitive_to_single_insight(
        cls,
        insights: list[AIInsightItem],
        request: ScopedInsightRequest,
    ) -> list[AIInsightItem]:
        """Keep exactly one insight grounded on the PRIMARY_TARGET assessment/evidence."""
        if not insights:
            return []

        primary = next(
            (
                a
                for a in request.assessments
                if any(
                    (c or "").upper() == "PRIMARY_TARGET"
                    for c in (a.reason_codes or [])
                )
            ),
            request.assessments[0] if request.assessments else None,
        )
        primary_id = primary.assessment_id if primary else None
        primary_evidence = set(primary.evidence_ids or []) if primary else set()
        primary_name = _norm(primary.display_label) if primary else ""
        target_ref = _norm(request.target_ref)

        def _score(item: AIInsightItem) -> tuple[int, int]:
            score = 0
            if primary_id and item.assessment_ref == primary_id:
                score += 4
            if primary_evidence and any(
                eid in primary_evidence for eid in item.evidence_ids
            ):
                score += 3
            interp = _norm(item.interpretation)
            if primary_name and primary_name in interp:
                score += 2
            if target_ref and target_ref in interp:
                score += 1
            if item.type != AIInsightType.INSUFFICIENT and item.interpretation.strip():
                score += 1
            return (score, len(item.interpretation))

        ranked = sorted(insights, key=_score, reverse=True)
        chosen = ranked[0]
        allowed = set(request.constraints.allowed_evidence_ids or [])
        evidence_ids = [
            eid
            for eid in chosen.evidence_ids
            if (not allowed or eid in allowed)
            and (not primary_evidence or eid in primary_evidence or eid in allowed)
        ]
        if not evidence_ids and primary_evidence:
            evidence_ids = [
                eid for eid in primary_evidence if not allowed or eid in allowed
            ][:3]
        if not evidence_ids and allowed:
            evidence_ids = list(allowed)[:1]

        return [
            chosen.model_copy(
                update={
                    "insight_id": chosen.insight_id or "INS-1",
                    "assessment_ref": primary_id or chosen.assessment_ref,
                    "explanation": None,
                    "recommendation": None,
                    "evidence_ids": evidence_ids,
                    "limitations": list(
                        dict.fromkeys(
                            [*(chosen.limitations or []), "COGNITIVE_SINGLE_INSIGHT"]
                        )
                    ),
                }
            )
        ]

    @staticmethod
    def _collapse_overview_to_single_paragraph(
        insights: list[AIInsightItem],
    ) -> list[AIInsightItem]:
        usable = [
            i
            for i in insights
            if i.type != AIInsightType.INSUFFICIENT and i.interpretation.strip()
        ]
        if not usable:
            return insights[:1] if insights else []

        primary = usable[0]
        if len(usable) == 1:
            return [primary]

        # Model returned multiple cards — keep one coherent paragraph from the first usable item.
        return [
            primary.model_copy(
                update={
                    "insight_id": primary.insight_id or "INS-OVERVIEW",
                    "evidence_ids": list(
                        dict.fromkeys(
                            eid for item in usable for eid in item.evidence_ids
                        )
                    )[:8],
                }
            )
        ]

    def _generation_config_version(self, request: ScopedInsightRequest) -> str:
        base = (request.generation_config_version or "3.0").strip() or "3.0"
        model = (self._model or "unknown").strip() or "unknown"
        if model in base:
            return base
        return f"{base}+{model}"

    def _build_response(
        self,
        request: ScopedInsightRequest,
        insights: list[AIInsightItem],
        status: AIInsightStatus,
        *,
        fallback_reason: str | None = None,
    ) -> StructuredAIInsightsResponse:
        return StructuredAIInsightsResponse(
            scope=request.scope,
            target_ref=request.target_ref,
            status=status,
            input_hash="",
            generated_at=datetime.now(UTC),
            schema_version=request.schema_version,
            policy_version=request.policy_version,
            generation_config_version=self._generation_config_version(request),
            insights=insights,
            fallback_reason=fallback_reason,
        )

    def _safe_fallback_response(
        self, request: ScopedInsightRequest, reason: str
    ) -> StructuredAIInsightsResponse:
        """Deterministic OVERVIEW paragraph when LLM fails (§6.8 SAFE_FALLBACK)."""
        text, insight_type = _synthesize_overview_paragraph(request.assessments)
        allowed = set(request.constraints.allowed_evidence_ids or [])
        evidence_ids = _overview_grounding_evidence(
            request.assessments, allowed, text, existing=None
        )

        insight = AIInsightItem(
            insight_id="INS-FALLBACK",
            assessment_ref=next(
                (
                    a.assessment_id
                    for a in request.assessments
                    if _is_performance_assessment(a)
                ),
                request.assessments[0].assessment_id if request.assessments else None,
            ),
            type=(
                insight_type
                if insight_type != AIInsightType.INSUFFICIENT
                else AIInsightType.WEAKNESS
            ),
            interpretation=text,
            explanation=None,
            evidence_ids=evidence_ids,
            recommendation=None,
            limitations=["SAFE_FALLBACK", reason[:120]],
        )
        return self._build_response(
            request,
            [insight],
            AIInsightStatus.SAFE_FALLBACK,
            fallback_reason=reason,
        )

    def _insufficient_response(
        self, request: ScopedInsightRequest, reason: str
    ) -> StructuredAIInsightsResponse:
        fallback_insight = AIInsightItem(
            insight_id="INS-001",
            assessment_ref=None,
            type=AIInsightType.INSUFFICIENT,
            interpretation="Chưa đủ dữ liệu để đưa ra nhận xét.",
            explanation=reason,
            evidence_ids=[],
            recommendation=None,
            limitations=[reason],
        )
        return self._build_response(
            request,
            [fallback_insight],
            AIInsightStatus.INSUFFICIENT_DATA,
            fallback_reason=reason,
        )

    def _failed_response(
        self, request: ScopedInsightRequest, reason: str
    ) -> StructuredAIInsightsResponse:
        return StructuredAIInsightsResponse(
            scope=request.scope,
            target_ref=request.target_ref,
            status=AIInsightStatus.FAILED,
            input_hash="",
            generated_at=None,
            schema_version=request.schema_version,
            policy_version=request.policy_version,
            generation_config_version=self._generation_config_version(request),
            insights=[],
            fallback_reason=reason,
        )
