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
from app.services.student_insight_fewshots import build_fewshot_block

logger = logging.getLogger(__name__)

_SYSTEM_BASE = """Bạn là trợ lý sư phạm hỗ trợ giáo viên nhận xét tình hình học tập của học sinh tiểu học và THCS.
Nhiệm vụ không phải liệt kê số liệu hay chuyển từng chỉ số thành câu, mà đọc hồ sơ đánh giá đã tính sẵn rồi viết nhận xét tự nhiên, mạch lạc, mang tính sư phạm (như trao đổi với phụ huynh/giáo viên).
Quy tắc bắt buộc:
- Chỉ dùng assessmentRef/evidenceId trong allowedAssessmentRefs và allowedEvidenceIds; chỉ dựa situationSummary và assessments được cung cấp.
- Không suy đoán nguyên nhân cảm xúc, thái độ hay tâm lý; không biến tương quan thành nhân quả.
- Không dùng các từ ngữ trong forbiddenClaims.
- Dùng đại từ "{pronoun}" để chỉ học sinh.
- Trả về đúng schema JSON được yêu cầu.
- Nếu không đủ bằng chứng, trả insight type=INSUFFICIENT."""

_SCOPE_PROMPTS: dict[AIInsightScope, str] = {
    AIInsightScope.OVERVIEW: """
Viết ĐÚNG MỘT đoạn nhận xét sổ liên lạc (2–4 câu chuyển ý, ~90–130 từ). type chỉ một giá trị: WEAKNESS|STRENGTH|TREND. explanation=null; recommendation=null.
evidenceIds = PERFORMANCE + mọi assessment được nhắc trong đoạn.

Cân nhắc các khía cạnh CÓ dữ liệu (bỏ qua nếu thiếu); nối thành đoạn văn, không liệt kê 4 mục:
1) Năng lực — diễn đạt lại openingHint/PERFORMANCE đúng SEVERITY (CRITICAL ≠ chỉ “còn yếu”; không nâng thành “khá/tốt”). Câu mở chỉ mô tả hiện trạng (kiến thức nền, phạm vi yếu); CẤM chen lời khuyên chung ngay đầu (“cần được hỗ trợ…”, “củng cố có trọng tâm…”). Không nhắc lại tên môn kiểu “môn Toán/môn …” — ngữ cảnh đã là lớp môn đó; dùng “kết quả học của em” / “học lực của em”.
2) Tư duy — dùng cognitiveProfile, nói năng lực thực tế (nhận diện dạng quen / giải thích bản chất / vận dụng giải bài), không đọc lần lượt nhãn “nhận biết, thông hiểu, vận dụng”. Nếu allCognitiveNeedImprovement=true: BẮT BUỘC có 1 vế tương đối (relativeStrongest vs relativeWeakest), ví dụ “em làm quen dạng nhận biết tốt hơn một chút; vẫn khó khi cần giải thích bản chất hoặc vận dụng bài” — CẤM cụm máy “đỡ hơn một phần”; CẤM khẳng định đã đạt/vững ở mức tương đối mạnh hơn; CẤM chỉ nói “khó khăn thông hiểu và vận dụng” mà bỏ nhận biết khi nhận biết là relativeStrongest.
3) Điểm yếu — BROAD: yếu trên nhiều chương nhưng chỉ nêu 1–2 tên knowledgeFocus; có thể gắn với 1 mục ngắn trong allowedRecommendationTargets (không bịa dạng ngoài list). Mục trong limitedEvidenceFocus / limitation SINGLE_ASSIGNMENT: diễn đạt thận trọng hơn (đã ghi nhận / cần củng cố thêm), không khẳng định chắc chắn ngang bằng mục có nhiều bài.
4) Xu hướng — chỉ 1 câu quan sát điểm số tăng/giảm rồi DỪNG (NOT_COMPARABLE_AS_ABILITY: không nói năng lực tiến bộ/thoái trào). CẤM mọi mệnh đề sau trend: “điều này cho thấy…”, “điều này cần được chú ý…”, “ảnh hưởng đến tiến bộ…”, “cần quan tâm hơn…”, “để cải thiện trong thời gian tới…”. Chuyên cần chỉ khi nghỉ nhiều; bỏ qua nếu đi học đầy đủ.

CẤM: KPI/%/Δ; nhãn nội bộ; bịa điểm mạnh; lời khuyên chung (“cố gắng hơn”, “để cải thiện kết quả”, “hãy chú ý ôn tập”, “củng cố có trọng tâm”, “cần được chú ý để cải thiện”); chép nguyên openingHint rồi dừng.""",
    AIInsightScope.KNOWLEDGE: """
Viết ĐÚNG MỘT đoạn nhận xét về node kiến thức/bài/chương trong targetRef (60–100 từ).
- Chỉ nhận định về assessments được cung cấp (node đích và ngữ cảnh cha/con nếu có).
- Nói rõ mức đánh giá đã có (NEEDS_IMPROVEMENT/PARTIAL/GOOD) bằng ngôn ngữ sư phạm, không chép nhãn nội bộ.
- Nếu có SINGLE_ASSIGNMENT / LIMITED_EVIDENCE: thận trọng (“đã ghi nhận trên bài đánh giá gần đây”).
- Hướng củng cố chỉ từ allowedRecommendationTargets (tên hiển thị); recommendation=null vẫn được — có thể lồng nửa câu ôn trong interpretation.
- CẤM KPI/%; CẤM suy thái độ/nguyên nhân; CẤM lời khuyên chung (“cố gắng hơn”).
- evidenceIds bắt buộc nonempty; explanation=null; recommendation=null; type=WEAKNESS|STRENGTH.""",
    AIInsightScope.COGNITIVE: """
Viết ĐÚNG MỘT đoạn nhận xét về MỨC TƯ DUY MỤC TIÊU (context.targetRef / assessment PRIMARY_TARGET), 60–100 từ.

QUY TẮC PHẠM VI TARGET (BẮT BUỘC):
- insights phải có ĐÚNG 1 phần tử.
- Chỉ nhận xét assessment mục tiêu (PRIMARY_TARGET / khớp targetRef theo name hoặc targetCode).
- Không tạo insight riêng cho Nhận biết/Thông hiểu/Vận dụng khác.
- comparisonContext chỉ dùng tối đa 1 vế so sánh tương đối nếu ALLOW_RELATIVE_COMPARE=true; không biến thành insight riêng.
- evidenceIds chỉ lấy từ assessment mục tiêu / allowedEvidenceIds.

QUY TẮC GIỚI HẠN DIỄN GIẢI:
- achievementRate/questionCount chỉ phản ánh kết quả tổng hợp.
- evidenceRichness=BASIC: chỉ nói mức độ đáp ứng yêu cầu của target; CẤM bịa “nắm khái niệm”, “mối liên hệ”, “nhận diện dạng bài”, “chọn phương pháp”, “bài toán mới”, “thực tiễn”.
- Chỉ mô tả thao tác cụ thể khi evidence/summary xác nhận.

CẤM KPI/%; CẤM CAUSAL_COGNITIVE / “ảnh hưởng đến…”; CẤM lời khuyên chung (“cần cải thiện hơn nữa”, “cần luyện tập”).
explanation=null; recommendation=null; type=WEAKNESS|STRENGTH.""",
    AIInsightScope.ASSIGNMENT: """
Nhiệm vụ: Nhận xét về một bài cụ thể (điểm bài, không suy trend dài hạn).""",
    AIInsightScope.ERROR_PATTERN: """
Nhiệm vụ: Mô tả lỗi tự luận đã ghi nhận và verified.""",
}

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
) -> str:
    """Remove whole sentences matching advice/overclaim phrases.

    Returns empty string when every sentence matches — caller must not
    fall back to the original (that would reintroduce forbidden wording).
    """
    if not text.strip():
        return text
    ban = phrases if phrases is not None else _GENERIC_ADVICE_PHRASES
    parts = re.split(r"(?<=[.!?…])\s+", text.strip())
    kept: list[str] = []
    for part in parts:
        if _contains_any(part, ban):
            continue
        kept.append(part)
    return " ".join(kept).strip()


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


def _looks_like_kpi_dump(text: str | None) -> bool:
    if not text:
        return False
    hits = sum(1 for p in _KPI_DUMP_PATTERNS if re.search(p, text, flags=re.IGNORECASE))
    return hits >= 2


def _synthesize_overview_paragraph(assessments: list[AIAssessmentRef]) -> tuple[str, AIInsightType]:
    """Deterministic pedagogical fallback when the model regurgitates KPIs."""
    perf = next((a for a in assessments if (a.dimension or "") == "PERFORMANCE"), None)
    weak = [
        a for a in assessments
        if (a.label or a.status_label) == "NEEDS_IMPROVEMENT"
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
        parts.append("Em đạt mức còn hạn chế; nhiều phần kiến thức cần được củng cố thêm.")
    elif band == "Khá":
        parts.append("Em đạt kết quả khá trong giai đoạn này; vẫn còn một số nội dung cần siết thêm.")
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
        parts.append("Chưa đủ mục thành thạo đủ điều kiện để khẳng định điểm mạnh hay điểm yếu nổi bật.")
        insight_type = AIInsightType.INSUFFICIENT

    if trend and trend.display_label:
        parts.append(trend.display_label.rstrip(".") + ".")
        if insight_type == AIInsightType.INSUFFICIENT:
            insight_type = AIInsightType.TREND

    if weak:
        parts.append("Nên ôn lại phần nền rồi luyện thêm dạng bài tương ứng trước khi sang bài mới.")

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
            if (a.label or "") == "NEEDS_IMPROVEMENT" and (a.dimension or "").upper() == "KNOWLEDGE":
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
    def __init__(self, openai_client: AsyncOpenAI, model: str = "gpt-4o-mini") -> None:
        self._client = openai_client
        self._model = model

    async def generate(self, request: ScopedInsightRequest) -> StructuredAIInsightsResponse:
        if not request.assessments:
            return self._insufficient_response(request, "NO_ASSESSMENTS_PROVIDED")

        try:
            messages = self._build_messages(request)
            raw_output = await self._call_llm(messages)
            validated_insights = self._validate_and_sanitize(
                raw_output,
                request.constraints,
                scope=request.scope,
                assessments=request.assessments,
            )
            if request.scope == AIInsightScope.OVERVIEW:
                validated_insights = self._collapse_overview_to_single_paragraph(validated_insights)
            elif request.scope == AIInsightScope.COGNITIVE:
                validated_insights = self._collapse_cognitive_to_single_insight(
                    validated_insights, request
                )
            if not validated_insights:
                if request.scope == AIInsightScope.OVERVIEW:
                    return self._safe_fallback_response(request, "NO_VALID_INSIGHTS")
                return self._insufficient_response(request, "NO_VALID_INSIGHTS")
            return self._build_response(request, validated_insights, status=AIInsightStatus.READY)
        except Exception as exc:
            logger.warning("StudentInsightGenerator failed: %s", exc)
            if request.scope == AIInsightScope.OVERVIEW and request.assessments:
                return self._safe_fallback_response(request, str(exc))
            return self._failed_response(request, str(exc))

    def _build_messages(self, request: ScopedInsightRequest) -> list[ChatCompletionMessageParam]:
        scope_prompt = _SCOPE_PROMPTS.get(request.scope, "").format(pronoun=request.student_pronoun)
        system_content = f"{_SYSTEM_BASE.format(pronoun=request.student_pronoun)}\n\n{scope_prompt}"
        fewshot = build_fewshot_block(request.scope)
        if fewshot:
            system_content = f"{system_content}\n\n{fewshot}"
        if request.scope == AIInsightScope.OVERVIEW:
            user_content = self._build_overview_user_content(request)
        elif request.scope in (AIInsightScope.KNOWLEDGE, AIInsightScope.COGNITIVE):
            user_content = self._build_scoped_user_content(request)
        else:
            user_content = self._build_detailed_user_content(request)
        return [
            {"role": "system", "content": system_content},
            {"role": "user", "content": user_content},
        ]

    def _build_overview_user_content(self, request: ScopedInsightRequest) -> str:
        """§6.3-shaped structured input: context / assessments / evidence / constraints.

        Numbers in evidence are grounding only — interpretation must not parrot KPIs.
        """
        ctx = request.context
        context_block = {
            "scope": "OVERVIEW",
            "subject": (ctx.subject_name if ctx else None) or "Toán",
            "locale": (ctx.locale if ctx else None) or "vi-VN",
            "timeRange": {
                "from": ctx.from_utc.isoformat() if ctx and ctx.from_utc else None,
                "to": ctx.to_utc_exclusive.isoformat() if ctx and ctx.to_utc_exclusive else None,
            },
            "assessmentPolicyVersion": (ctx.policy_version if ctx else None) or request.policy_version,
        }

        assessments_block = []
        for a in request.assessments:
            is_perf = _is_performance_assessment(a)
            assessments_block.append(
                {
                    "id": a.assessment_id,
                    "name": (a.display_label or a.assessment_id).strip(),
                    "dimension": a.dimension,
                    "status": a.status or a.status_label,
                    "label": a.label or a.status_label,
                    "reasonCodes": list(a.reason_codes or [])[: (14 if is_perf else 8)],
                    "limitations": list(a.limitations or [])[: (12 if is_perf else 5)],
                    "evidenceIds": list(a.evidence_ids or [])[:5],
                }
            )

        situation_summary = self._build_overview_situation_summary(request.assessments)

        evidence_block = []
        for e in request.evidence[:30]:
            row: dict = {
                "id": e.evidence_id,
                "type": e.type,
                "summary": e.summary,
                "targetRef": e.evidence_id.split(":", 1)[-1] if ":" in e.evidence_id else e.evidence_id,
            }
            if e.achievement_rate is not None:
                row["achievementRate"] = round(float(e.achievement_rate), 3)
            if e.question_count is not None:
                row["questionCount"] = e.question_count
            if e.assignment_count is not None:
                row["assignmentCount"] = e.assignment_count
            if e.earned_score is not None:
                row["earnedScore"] = e.earned_score
            if e.possible_score is not None:
                row["possibleScore"] = e.possible_score
            evidence_block.append(row)

        constraints = request.constraints
        constraints_block = {
            "allowedAssessmentRefs": list(constraints.allowed_assessment_refs),
            "allowedEvidenceIds": list(constraints.allowed_evidence_ids),
            "allowedRecommendationTargets": list(constraints.allowed_recommendation_targets)[:5],
            "allowNewLabels": False,
            "allowCausalInference": False,
            "forbiddenClaims": list(constraints.forbidden_claims),
            "language": "vi",
        }

        invent_weakness_blocked = INVENT_WEAKNESS in constraints.forbidden_claims
        # User = data only; do not restate system pedagogy (avoids prompt duplication).
        writing_rules = [
            "evidenceIds = PERFORMANCE + assessment được nhắc tên trong interpretation.",
            "Hướng ôn/dạng cụ thể chỉ lấy từ allowedRecommendationTargets hoặc knowledgeFocus.",
        ]
        if invent_weakness_blocked:
            writing_rules.append("Không bịa điểm yếu/điểm mạnh ngoài assessments.")

        payload = {
            "context": context_block,
            "situationSummary": situation_summary,
            "assessments": assessments_block,
            "evidence": evidence_block,
            "constraints": constraints_block,
            "writingRules": writing_rules,
        }
        return (
            "Hồ sơ đánh giá (Backend). Viết interpretation theo system prompt; "
            "không tính lại số liệu; không đổi nhãn.\n\n"
            f"{json.dumps(payload, ensure_ascii=False, indent=2)}\n\n"
            'JSON: {"insights":[{"insightId":"INS-1","type":"WEAKNESS",'
            '"interpretation":"...","explanation":null,"recommendation":null,'
            '"evidenceIds":["E1"],"limitations":[]}]}'
        )

    def _build_scoped_user_content(self, request: ScopedInsightRequest) -> str:
        """§6.3 JSON pack for KNOWLEDGE / COGNITIVE drill-down scopes."""
        ctx = request.context
        assessments_block = []
        for a in request.assessments:
            # Keep wire lean: comparison codes move to comparisonContext for COGNITIVE.
            lims = list(a.limitations or [])
            if request.scope == AIInsightScope.COGNITIVE:
                lims = [
                    lim
                    for lim in lims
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
        # Aggregate-only evidence (rate/count, short summary) → force general wording.
        rich_summaries = [
            e for e in request.evidence
            if (e.summary or "").strip()
            and (e.summary or "").strip().casefold()
            not in {"vận dụng", "nhận biết", "thông hiểu", "recognize", "understand", "apply"}
        ]
        evidence_richness = "DETAILED" if rich_summaries else "BASIC"
        writing_rules = [
            "Đúng 1 insight; evidenceIds không rỗng.",
            "Không KPI; chỉ dùng whitelist targets/refs.",
        ]
        if evidence_richness == "BASIC":
            writing_rules.append(
                "evidenceRichness=BASIC: chỉ nhận xét tổng quát theo label của target; "
                "CẤM bịa thao tác/biểu hiện cụ thể; CẤM lời khuyên luyện tập."
            )
        if request.scope == AIInsightScope.COGNITIVE:
            writing_rules.append(
                "Chỉ nhận xét PRIMARY_TARGET/targetRef; comparisonContext không thành insight riêng."
            )

        payload: dict = {
            "context": {
                "scope": request.scope.value,
                "targetRef": request.target_ref,
                "subject": (ctx.subject_name if ctx else None) or "Toán",
                "locale": (ctx.locale if ctx else None) or "vi-VN",
                "assessmentPolicyVersion": (ctx.policy_version if ctx else None)
                or request.policy_version,
            },
            "assessments": assessments_block,
            "evidence": evidence_block,
            "evidenceRichness": evidence_richness,
            "constraints": {
                "allowedAssessmentRefs": list(constraints.allowed_assessment_refs),
                "allowedEvidenceIds": list(constraints.allowed_evidence_ids),
                "allowedRecommendationTargets": list(
                    constraints.allowed_recommendation_targets
                )[:5],
                "allowNewLabels": False,
                "allowCausalInference": False,
                "forbiddenClaims": list(constraints.forbidden_claims),
                "language": "vi",
            },
            "writingRules": writing_rules,
        }
        if request.scope == AIInsightScope.COGNITIVE:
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
    def _build_overview_situation_summary(assessments: list[AIAssessmentRef]) -> dict | None:
        """Pedagogical brief for OVERVIEW: ability / cognitive / weakness focus / trend notes."""
        # Prefer dimension so aliased ids (A6) still resolve after AiWireAliasMapper.
        perf = next((a for a in assessments if _is_performance_assessment(a)), None)
        if perf is None:
            return None

        reasons = list(perf.reason_codes or [])
        lims = list(perf.limitations or [])

        def _code_after(prefix: str) -> str | None:
            for code in reasons:
                if code.startswith(prefix):
                    return code[len(prefix) :]
            for lim in lims:
                if lim.startswith(prefix):
                    return lim[len(prefix) :]
            return None

        def _pipe_list(prefix: str) -> list[str]:
            raw = _code_after(prefix)
            if not raw:
                return []
            return [part.strip() for part in raw.split("|") if part.strip()]

        knowledge_focus = [
            (a.display_label or a.assessment_id).strip()
            for a in assessments
            if (a.label or a.status_label or "").upper() == "NEEDS_IMPROVEMENT"
            and (a.dimension or "").upper() == "KNOWLEDGE"
        ]
        # Fallback: non-cognitive NEEDS_IMPROVEMENT (lesson/chapter ids may still be KNOWLEDGE dim).
        if not knowledge_focus:
            knowledge_focus = [
                (a.display_label or a.assessment_id).strip()
                for a in assessments
                if (a.label or a.status_label or "").upper() == "NEEDS_IMPROVEMENT"
                and (a.dimension or "").upper() != "COGNITIVE"
                and not _is_performance_assessment(a)
            ]

        weak_chapter_count_raw = _code_after("WEAK_CHAPTER_COUNT:")
        try:
            weak_chapter_count = int(weak_chapter_count_raw) if weak_chapter_count_raw else len(
                _pipe_list("WEAK_CHAPTERS:")
            )
        except ValueError:
            weak_chapter_count = len(_pipe_list("WEAK_CHAPTERS:"))

        cog_labels_raw = _pipe_list("COGNITIVE_LABELS:")
        cognitive_labels: dict[str, str] = {}
        for part in cog_labels_raw:
            if ":" in part:
                name, label = part.rsplit(":", 1)
                cognitive_labels[name.strip()] = label.strip()

        trend = next((a for a in assessments if (a.dimension or "").upper() == "TREND"), None)
        attendance = next((a for a in assessments if (a.dimension or "").upper() == "ATTENDANCE"), None)

        trend_note = None
        if trend is not None:
            label = (trend.label or trend.status_label or "").upper()
            if label == "DOWN":
                trend_note = "Điểm số gần đây có xu hướng giảm (chỉ nói điểm số nếu NOT_COMPARABLE)."
            elif label == "UP":
                trend_note = "Điểm số gần đây có xu hướng tăng (chỉ nói điểm số nếu NOT_COMPARABLE)."
            elif label == "STABLE":
                trend_note = "Điểm số gần đây tương đối ổn định."
            else:
                trend_note = (trend.display_label or "").strip() or None

        attendance_note = None
        if attendance is not None:
            reasons_att = " ".join(attendance.reason_codes or [])
            if "ATTENDANCE_OK" in reasons_att or "RATE:100" in reasons_att:
                attendance_note = "Đi học đầy đủ — không cần nhấn mạnh; không dùng để xoa dịu học lực."
            else:
                attendance_note = (attendance.display_label or "").strip() or "Có tín hiệu chuyên cần cần lưu ý."

        relative_strongest = _code_after("COGNITIVE_STRONGEST:")
        relative_weakest = _code_after("COGNITIVE_WEAKEST:")
        order = _pipe_list("COGNITIVE_ORDER_STRONG_TO_WEAK:")

        return {
            "performanceLabel": perf.label or perf.status_label,
            "severity": _code_after("SEVERITY:"),
            "weaknessScope": _code_after("WEAKNESS_SCOPE:"),
            "weakChapterCount": weak_chapter_count,
            "weakChapters": _pipe_list("WEAK_CHAPTERS:"),
            "openingHint": (perf.display_label or "").strip() or None,
            "cognitiveProfile": {
                "orderStrongToWeak": order,
                "relativeStrongest": relative_strongest,
                "relativeWeakest": relative_weakest,
                "labels": cognitive_labels,
                "weakBuckets": _pipe_list("WEAK_COGNITIVE:"),
            },
            "knowledgeFocus": knowledge_focus[:2],
            "priorityFocus": knowledge_focus[:2],
            "limitedEvidenceFocus": _pipe_list("LIMITED_EVIDENCE:"),
            "trendNote": trend_note,
            "attendanceNote": attendance_note,
            "allCognitiveNeedImprovement": bool(
                cognitive_labels
                and all(v.upper() == "NEEDS_IMPROVEMENT" for v in cognitive_labels.values())
            ),
        }

    def _build_detailed_user_content(self, request: ScopedInsightRequest) -> str:
        assessments_text = "\n".join(
            f"- {a.assessment_id}: {a.display_label}"
            + (f" dim={a.dimension}" if a.dimension else "")
            + (f" label={a.label or a.status_label}" if (a.label or a.status_label) else "")
            + (f" rate={a.achievement_rate:.0%}" if a.achievement_rate is not None else "")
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
        evidence_text = "\n".join(evidence_lines) if evidence_lines else "Không có bằng chứng chi tiết."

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
- forbiddenClaims: {", ".join(constraints.forbidden_claims) or "Không có"}
- recommendation là object {{"targetRef","text"}} hoặc null.
- Trả về JSON với field "insights".
"""

    async def _call_llm(self, messages: list[ChatCompletionMessageParam]) -> LLMInsightsOutputRaw:
        # gpt-6.1-sol / gpt-5* reasoning: omit temperature; use max_completion_tokens.
        from app.clients.openai_client import (
            _completion_kwargs,
            _model_accepts_temperature,
            _resolve_reasoning_effort,
            meter_usage,
            usage_from_response,
        )

        kwargs = _completion_kwargs(
            model=self._model,
            temperature=0.3,
            messages=messages,
            response_format={"type": "json_object"},
            reasoning_effort=_resolve_reasoning_effort(self._model),
        )
        if _model_accepts_temperature(self._model):
            kwargs["max_tokens"] = 1500
        else:
            kwargs["max_completion_tokens"] = 2500

        response = await self._client.chat.completions.create(**kwargs)
        meter_usage(self._model, usage_from_response(response))
        content = response.choices[0].message.content or "{}"
        raw_data = json.loads(content)
        return LLMInsightsOutputRaw.model_validate(raw_data)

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
        attitude_from_attendance_blocked = ATTITUDE_FROM_ATTENDANCE in constraints.forbidden_claims
        soften_with_attendance_blocked = SOFTEN_WITH_ATTENDANCE in constraints.forbidden_claims
        is_overview = scope == AIInsightScope.OVERVIEW
        assessment_list = assessments or []

        for item in raw.insights:
            # Foreign assessment refs are dropped entirely.
            if item.assessment_ref and allowed_refs and item.assessment_ref not in allowed_refs:
                continue

            # Evidence ids restricted to the whitelist.
            filtered_evidence = [
                eid for eid in item.evidence_ids if not allowed_evidence or eid in allowed_evidence
            ]

            insight_type = _normalize_insight_type(item.type)

            interpretation = item.interpretation
            explanation = None if is_overview else item.explanation
            limitations = list(item.limitations or [])
            recommendation: AIInsightRecommendation | None = None
            if not is_overview:
                recommendation = item.normalized_recommendation()
                if recommendation is not None:
                    if recommendation.target_ref and allowed_targets:
                        if recommendation.target_ref not in allowed_targets:
                            recommendation = None
                    elif recommendation.text and allowed_targets:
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
            if is_overview or scope == AIInsightScope.COGNITIVE:
                # Overview: drop whole advice / overclaim sentences.
                # Cognitive: drop advice closers only; scrub invented context in-place below.
                strip_phrases = (
                    _GENERIC_ADVICE_PHRASES + invented_src
                    if is_overview
                    else _GENERIC_ADVICE_PHRASES
                )
                if _contains_any(interpretation, strip_phrases):
                    stripped = _strip_generic_advice_sentences(
                        interpretation, phrases=strip_phrases
                    )
                    if stripped != interpretation:
                        if stripped:
                            interpretation = stripped
                        elif scope == AIInsightScope.COGNITIVE:
                            interpretation = (
                                "Kết quả của em ở mức tư duy mục tiêu còn hạn chế "
                                "trên các bài đã đánh giá."
                            )
                        if "GENERIC_ADVICE_STRIPPED" not in limitations:
                            limitations = [*limitations, "GENERIC_ADVICE_STRIPPED"]
            if scope == AIInsightScope.COGNITIVE:
                scrubbed = _scrub_invented_context_phrases(interpretation)
                if scrubbed != interpretation:
                    interpretation = scrubbed
                    if "INVENTED_CONTEXT_SCRUBBED" not in limitations:
                        limitations = [*limitations, "INVENTED_CONTEXT_SCRUBBED"]

            rec_text = recommendation.text if recommendation else None
            text_blob = " ".join(t for t in (interpretation, explanation, rec_text) if t)
            kpi_dump = is_overview and _looks_like_kpi_dump(interpretation)
            is_cognitive = scope == AIInsightScope.COGNITIVE
            forbidden_hit = (
                _contains_any(text_blob, _LAZINESS_PHRASES)
                or (ability_forbidden and _contains_any(text_blob, _ABILITY_PROGRESS_PHRASES))
                or (
                    (is_overview or is_cognitive)
                    and _contains_any(text_blob, _GENERIC_ADVICE_PHRASES)
                )
                or (
                    (is_overview or is_cognitive)
                    and _contains_any(text_blob, invented_src)
                )
                or (
                    (is_overview or is_cognitive)
                    and _contains_any(text_blob, _CAUSAL_TREND_PHRASES)
                )
                or (
                    attitude_from_attendance_blocked
                    and _contains_any(text_blob, _ATTITUDE_PRAISE_PHRASES)
                )
                or (
                    soften_with_attendance_blocked
                    and _contains_any(text_blob, _ATTENDANCE_SOFTEN_PHRASES)
                )
            )

            missing_evidence = (
                insight_type != AIInsightType.INSUFFICIENT
                and not filtered_evidence
                and not is_overview
            )

            if kpi_dump and assessment_list:
                interpretation, insight_type = _synthesize_overview_paragraph(assessment_list)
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
            elif forbidden_hit and (is_overview or is_cognitive):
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

            validated.append(AIInsightItem(
                insight_id=item.insight_id,
                assessment_ref=assessment_ref,
                type=insight_type,
                interpretation=interpretation,
                explanation=explanation,
                evidence_ids=filtered_evidence,
                recommendation=recommendation,
                limitations=limitations,
            ))

        return validated

    @staticmethod
    def _build_cognitive_comparison_context(
        assessments: list[AIAssessmentRef],
    ) -> dict | None:
        primary = next(
            (
                a
                for a in assessments
                if any((c or "").upper() == "PRIMARY_TARGET" for c in (a.reason_codes or []))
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
            "targetName": (primary.display_label or primary.assessment_id or "").strip(),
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
                if any((c or "").upper() == "PRIMARY_TARGET" for c in (a.reason_codes or []))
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
            if primary_evidence and any(eid in primary_evidence for eid in item.evidence_ids):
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
            evidence_ids = [eid for eid in primary_evidence if not allowed or eid in allowed][:3]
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
                        dict.fromkeys([*(chosen.limitations or []), "COGNITIVE_SINGLE_INSIGHT"])
                    ),
                }
            )
        ]

    @staticmethod
    def _collapse_overview_to_single_paragraph(
        insights: list[AIInsightItem],
    ) -> list[AIInsightItem]:
        usable = [i for i in insights if i.type != AIInsightType.INSUFFICIENT and i.interpretation.strip()]
        if not usable:
            return insights[:1] if insights else []

        primary = usable[0]
        if len(usable) == 1:
            return [
                primary.model_copy(
                    update={
                        "explanation": None,
                        "recommendation": None,
                    }
                )
            ]

        # Model returned multiple cards — keep one coherent paragraph from the first usable item only.
        return [
            primary.model_copy(
                update={
                    "insight_id": primary.insight_id or "INS-OVERVIEW",
                    "explanation": None,
                    "recommendation": None,
                    "evidence_ids": list(
                        dict.fromkeys(eid for item in usable for eid in item.evidence_ids)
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
            type=insight_type if insight_type != AIInsightType.INSUFFICIENT else AIInsightType.WEAKNESS,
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
