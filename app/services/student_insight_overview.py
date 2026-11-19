"""Overview-specific payload packing and post-LLM validation."""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

from app.schemas.student_insight import (
    AIAssessmentRef,
    AIInsightType,
    LLMInsightItemRaw,
    LLMInsightsOutputRaw,
    ScopedInsightRequest,
)

_ALLOWED_TYPES = frozenset(
    {
        AIInsightType.WEAKNESS.value,
        AIInsightType.STRENGTH.value,
        AIInsightType.TREND.value,
        AIInsightType.INSUFFICIENT.value,
    }
)

# Limitations that may appear on PERFORMANCE without duplicating situationSummary.
_PERF_KEEP_LIMITATION_PREFIXES = (
    "NO_STRENGTH",
    "LIMITED_EVIDENCE",
    "SINGLE_ASSIGNMENT",
    "NOT_COMPARABLE",
    "NOT_STRUCTURALLY",
    "INSUFFICIENT",
)

_PERF_DROP_REASON_PREFIXES = (
    "COGNITIVE_",
    "WEAK_COGNITIVE",
    "WEAK_CHAPTER",
    "WEAKNESS_SCOPE",
    "SEVERITY:",
    "AVG_ON",
    "ACHIEVEMENT_RATE",
    "RATE:",
    "SCORE_",
    "HAS_STRENGTH",
)

_NUMERIC_REASON = re.compile(r"(RATE|AVG|SCORE|COUNT|PCT|PERCENT|ACHIEVEMENT)", re.I)

# Bare advice (no knowledge anchor in the same sentence) — keep "nên chưa thể…" allowed.
_ADVICE_RE = re.compile(
    r"(cần\s+(cải\s*thiện|củng\s*cố|ôn\s*tập|cố\s*gắng|chú\s*ý))"
    r"|(em\s+nên\b)|(nên\s+(ôn|cố|chú|cải|củng))"
    r"|\bhãy\b|trong\s+thời\s+gian\s+tới|để\s+nâng\s+cao",
    re.IGNORECASE,
)
# Always banned regardless of knowledge anchor.
_SUBJECT_RE = re.compile(r"\btoán\s*học\b|(?<![\w])toán(?![\w])", re.IGNORECASE)
_INVENTED_CONTEXT_RE = re.compile(r"thực\s+tiễn|đời\s+sống", re.IGNORECASE)
# Sentence has a concrete learning target → advice phrases are allowed.
_KNOWLEDGE_MARKER_RE = re.compile(
    r"(chương|bài\s|nội\s*dung|phương\s*trình|đa\s*thức|nhân\s*tử|"
    r"căn\s*thức|đổi\s*dấu|phân\s*phối|điều\s*kiện|"
    r"vận\s*dụng|thông\s*hiểu|nhận\s*biết|hệ\s*thức|"
    r"kiến\s*thức|dạng\s*bài|chủ\s*đề|mức\s+tư\s+duy|"
    r"lỗi\s|phép\s*tính|biến\s*đổi)",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"\d+\s*%")
_INTERNAL_CODE_RE = re.compile(r"\b[A-Z]{3,}_[A-Z_]+\b")
_VAGUE_ERROR_RE = re.compile(r"sai\s+phép\s+toán", re.IGNORECASE)

# Advice scrub — only applied to sentences WITHOUT a knowledge anchor.
_ADVICE_SCRUB_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"là nơi em cần chú ý nhiều hơn", re.IGNORECASE),
        "là nội dung em còn gặp nhiều khó khăn",
    ),
    (
        re.compile(r"em cần chú ý nhiều hơn", re.IGNORECASE),
        "em còn gặp nhiều khó khăn",
    ),
    (
        re.compile(
            r"cần\s+(cải\s*thiện|củng\s*cố|ôn\s*tập|cố\s*gắng|chú\s*ý)([^.!?]*)",
            re.IGNORECASE,
        ),
        "còn gặp hạn chế\\2",
    ),
    (re.compile(r"\bem nên\b", re.IGNORECASE), "em còn"),
    (re.compile(r"\bhãy\b", re.IGNORECASE), ""),
    (re.compile(r"trong thời gian tới", re.IGNORECASE), ""),
    (re.compile(r"để nâng cao[^.!?]*(?:[.!?]|$)", re.IGNORECASE), "."),
)

# Always scrub subject + non-comparable trend leaks.
_ALWAYS_SCRUB_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\btoán học\b", re.IGNORECASE), ""),
    (re.compile(r"(?<![\w])toán(?![\w])", re.IGNORECASE), ""),
    (re.compile(r"thực\s+tiễn", re.IGNORECASE), ""),
    (re.compile(r"đời\s+sống", re.IGNORECASE), ""),
    (
        re.compile(
            r"[^.!?]*điểm\s*số[^.!?]*(tăng|giảm)[^.!?]*(tương\s+đương|so\s+sánh|năng\s+lực)[^.!?]*[.!?]?",
            re.IGNORECASE,
        ),
        "",
    ),
    (
        re.compile(r"[^.!?]*chưa\s+tương\s+đương[^.!?]*[.!?]?", re.IGNORECASE),
        "",
    ),
    (
        re.compile(
            r"[^.!?]*điểm\s*số\s+các\s+bài\s+gần\s+đây\s+có\s+(tăng|giảm)[^.!?]*[.!?]?",
            re.IGNORECASE,
        ),
        "",
    ),
)

VERIFIED_ERROR_KEYWORDS: dict[str, tuple[str, ...]] = {
    "TRANSPOSE_SIGN_ERROR": ("đổi dấu", "chuyển vế"),
    "DISTRIBUTIVE_PROPERTY_ERROR": ("phân phối",),
    "SIGN_ARITHMETIC_ERROR": ("số âm", "nhầm dấu"),
    "FACTORISATION_ERROR": ("nhân tử", "phân tích đa thức"),
    "MISSING_DOMAIN_CONDITION": ("điều kiện xác định",),
    "UNJUSTIFIED_CONCLUSION": ("kết luận", "căn cứ"),
    "CALCULATION_ERROR": ("tính toán",),
    "ALGEBRAIC_ERROR": ("đại số", "biến đổi"),
    "LOGICAL_ERROR": ("lập luận",),
    "CONDITION_ERROR": ("điều kiện",),
}

OVERVIEW_JSON_SCHEMA: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "student_insight_overview",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "insights": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 1,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "insightId": {"type": "string"},
                            "type": {
                                "type": "string",
                                "enum": [
                                    "WEAKNESS",
                                    "STRENGTH",
                                    "TREND",
                                    "INSUFFICIENT",
                                ],
                            },
                            "interpretation": {"type": "string"},
                            "explanation": {"type": "string"},
                            "recommendation": {
                                "type": "object",
                                "additionalProperties": False,
                                "properties": {
                                    "targetRef": {"type": "string"},
                                    "text": {"type": "string"},
                                },
                                "required": ["targetRef", "text"],
                            },
                            "evidenceIds": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                            "limitations": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                        },
                        "required": [
                            "insightId",
                            "type",
                            "interpretation",
                            "explanation",
                            "recommendation",
                            "evidenceIds",
                            "limitations",
                        ],
                    },
                }
            },
            "required": ["insights"],
        },
    },
}

HIGHLIGHTS_JSON_SCHEMA: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "student_insight_highlights",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "insights": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 1,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "insightId": {"type": "string"},
                            "type": {
                                "type": "string",
                                "enum": ["STRENGTH", "WEAKNESS", "INSUFFICIENT"],
                            },
                            "interpretation": {"type": "string"},
                            "explanation": {"type": "string"},
                            "recommendation": {
                                "type": "object",
                                "additionalProperties": False,
                                "properties": {
                                    "targetRef": {"type": "string"},
                                    "text": {"type": "string"},
                                },
                                "required": ["targetRef", "text"],
                            },
                            "evidenceIds": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                            "limitations": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                            "strengthNarrative": {"type": "string"},
                            "weaknessNarrative": {"type": "string"},
                        },
                        "required": [
                            "insightId",
                            "type",
                            "interpretation",
                            "explanation",
                            "recommendation",
                            "evidenceIds",
                            "limitations",
                            "strengthNarrative",
                            "weaknessNarrative",
                        ],
                    },
                }
            },
            "required": ["insights"],
        },
    },
}


def _norm(text: str | None) -> str:
    return unicodedata.normalize("NFC", text or "").casefold()


def _is_performance(assessment: AIAssessmentRef) -> bool:
    dim = (assessment.dimension or "").upper()
    if dim == "PERFORMANCE":
        return True
    aid = (assessment.assessment_id or "").upper()
    return "PERFORMANCE" in aid or aid.endswith(":ABILITY") or ":ABILITY" in aid


def _is_error_evaluated(assessment: AIAssessmentRef) -> bool:
    dim = (assessment.dimension or "").upper()
    if not dim.startswith("ERROR"):
        return False
    status = (assessment.status or assessment.status_label or "").upper()
    return status in {"EVALUATED", "READY", ""} or "EVALUATED" in status


def _code_after(sources: list[str], prefix: str) -> str | None:
    for code in sources:
        if code.startswith(prefix):
            return code[len(prefix) :]
    return None


def _pipe_list(sources: list[str], prefix: str) -> list[str]:
    raw = _code_after(sources, prefix)
    if not raw:
        return []
    return [part.strip() for part in raw.split("|") if part.strip()]


def _primary_evidence_id(assessment: AIAssessmentRef) -> str | None:
    ids = list(assessment.evidence_ids or [])
    return ids[0] if ids else None


def _filter_perf_limitations(limitations: list[str]) -> list[str]:
    kept: list[str] = []
    for lim in limitations:
        upper = lim.upper()
        if upper.startswith(
            (
                "COGNITIVE_",
                "WEAK_COGNITIVE",
                "WEAK_CHAPTER",
                "SEVERITY",
                "WEAKNESS_SCOPE",
            )
        ):
            continue
        if any(upper.startswith(p) for p in _PERF_KEEP_LIMITATION_PREFIXES):
            kept.append(lim)
            continue
        # Keep short plain codes that look like LLM-copyable limitations.
        if ":" not in lim and lim.isupper():
            kept.append(lim)
    return kept[:8]


def _filter_reason_codes(assessment: AIAssessmentRef, *, is_perf: bool) -> list[str]:
    codes = list(assessment.reason_codes or [])
    out: list[str] = []
    for code in codes:
        upper = code.upper()
        if _NUMERIC_REASON.search(upper):
            continue
        if is_perf and any(upper.startswith(p) for p in _PERF_DROP_REASON_PREFIXES):
            continue
        # Keep verified taxonomy codes and a few qualitative flags.
        if upper.startswith(
            (
                "VERIFIED_",
                "PRIMARY_",
                "NOT_COMPARABLE",
                "NOT_STRUCTURALLY",
                "NO_STRENGTH",
            )
        ):
            out.append(code)
            continue
        if not is_perf and ":" not in code:
            out.append(code)
    return out[:8]


def _extract_verified_errors(assessments: list[AIAssessmentRef]) -> list[str]:
    codes: list[str] = []
    seen: set[str] = set()
    for a in assessments:
        if not _is_error_evaluated(a):
            continue
        for raw in list(a.reason_codes or []) + list(a.limitations or []):
            value = raw
            if raw.upper().startswith("VERIFIED_CODE:"):
                value = raw.split(":", 1)[1].strip()
            elif raw.upper().startswith("VERIFIED_CATEGORY:"):
                # Prefer codes; categories collected only if no codes later.
                continue
            elif not raw.upper().endswith("_ERROR") and "ERROR" not in raw.upper():
                if raw.upper() in {
                    "TRANSPOSE_SIGN_ERROR",
                    "DISTRIBUTIVE_PROPERTY_ERROR",
                    "SIGN_ARITHMETIC_ERROR",
                    "FACTORISATION_ERROR",
                    "MISSING_DOMAIN_CONDITION",
                    "UNJUSTIFIED_CONCLUSION",
                }:
                    value = raw
                else:
                    continue
            key = value.strip().upper()
            if not key or key in seen:
                continue
            # Skip bare categories when we will also have codes — still allow category-only packs.
            if key.endswith("_ERROR") or key in {
                "MISSING_DOMAIN_CONDITION",
                "UNJUSTIFIED_CONCLUSION",
            }:
                seen.add(key)
                codes.append(value.strip())
    if codes:
        return codes
    # Fall back to VERIFIED_CATEGORY when no codes.
    for a in assessments:
        if not _is_error_evaluated(a):
            continue
        for raw in a.reason_codes or []:
            if raw.upper().startswith("VERIFIED_CATEGORY:"):
                value = raw.split(":", 1)[1].strip()
                key = value.upper()
                if key and key not in seen:
                    seen.add(key)
                    codes.append(value)
    return codes


def _significant_absence(attendance: AIAssessmentRef | None) -> bool:
    if attendance is None:
        return False
    blob = (
        " ".join(attendance.reason_codes or [])
        + " "
        + " ".join(attendance.limitations or [])
    )
    upper = blob.upper()
    if "ATTENDANCE_OK" in upper or "RATE:100" in upper or "ABSENCE:0" in upper:
        return False
    label = (attendance.label or attendance.status_label or "").upper()
    if label in {"GOOD", "OK", "FULL"}:
        return False
    # Explicit absence / concern signals.
    if any(
        tok in upper
        for tok in ("ABSENCE", "ABSENT", "LOW", "POOR", "CONCERN", "MISSING")
    ):
        return True
    # Default: treat unlabeled attendance as not significant (omit).
    return False


def _trend_comparable(trend: AIAssessmentRef | None) -> bool:
    if trend is None:
        return True
    blob = " ".join(
        list(trend.reason_codes or []) + list(trend.limitations or [])
    ).upper()
    return "NOT_COMPARABLE" not in blob and "NOT_STRUCTURALLY" not in blob


def build_overview_situation_summary(
    assessments: list[AIAssessmentRef],
) -> dict[str, Any] | None:
    """Summarize the performance assessment the overview prompt is allowed to cite."""

    perf = next((a for a in assessments if _is_performance(a)), None)
    if perf is None:
        return None

    reasons = list(perf.reason_codes or [])
    lims = list(perf.limitations or [])
    sources = reasons + lims

    knowledge_focus = [
        (a.display_label or a.assessment_id).strip()
        for a in assessments
        if (a.label or a.status_label or "").upper() == "NEEDS_IMPROVEMENT"
        and (a.dimension or "").upper() == "KNOWLEDGE"
    ]
    if not knowledge_focus:
        knowledge_focus = [
            (a.display_label or a.assessment_id).strip()
            for a in assessments
            if (a.label or a.status_label or "").upper() == "NEEDS_IMPROVEMENT"
            and (a.dimension or "").upper() != "COGNITIVE"
            and not _is_performance(a)
            and not (a.dimension or "").upper().startswith("ERROR")
            and (a.dimension or "").upper() not in {"TREND", "ATTENDANCE"}
        ]

    weak_chapter_count_raw = _code_after(sources, "WEAK_CHAPTER_COUNT:")
    try:
        weak_chapter_count = (
            int(weak_chapter_count_raw)
            if weak_chapter_count_raw
            else len(_pipe_list(sources, "WEAK_CHAPTERS:"))
        )
    except ValueError:
        weak_chapter_count = len(_pipe_list(sources, "WEAK_CHAPTERS:"))

    cog_labels_raw = _pipe_list(sources, "COGNITIVE_LABELS:")
    cognitive_labels: dict[str, str] = {}
    for part in cog_labels_raw:
        if ":" in part:
            name, label = part.rsplit(":", 1)
            cognitive_labels[name.strip()] = label.strip()

    # Also read cognitive assessments directly for labels / strengthFocus.
    for a in assessments:
        if (a.dimension or "").upper() != "COGNITIVE":
            continue
        name = (a.display_label or a.assessment_id).strip()
        label = (a.label or a.status_label or "").strip()
        if name and label:
            cognitive_labels.setdefault(name, label)

    strength_focus = [
        name for name, label in cognitive_labels.items() if label.upper() == "GOOD"
    ]
    for a in assessments:
        if (a.dimension or "").upper() != "KNOWLEDGE":
            continue
        if (a.label or a.status_label or "").upper() == "GOOD":
            strength_focus.append((a.display_label or a.assessment_id).strip())

    trend = next(
        (a for a in assessments if (a.dimension or "").upper() == "TREND"), None
    )
    attendance = next(
        (a for a in assessments if (a.dimension or "").upper() == "ATTENDANCE"), None
    )

    summary: dict[str, Any] = {
        "performanceLabel": perf.label or perf.status_label,
        "severity": _code_after(sources, "SEVERITY:"),
        "weaknessScope": _code_after(sources, "WEAKNESS_SCOPE:"),
        "weakChapterCount": weak_chapter_count,
        "weakChapters": _pipe_list(sources, "WEAK_CHAPTERS:"),
        "openingHint": (perf.display_label or "").strip() or None,
        "cognitiveProfile": {
            "orderStrongToWeak": _pipe_list(sources, "COGNITIVE_ORDER_STRONG_TO_WEAK:")
            or [n for n, _ in cognitive_labels.items()],
            "relativeStrongest": _code_after(sources, "COGNITIVE_STRONGEST:"),
            "relativeWeakest": _code_after(sources, "COGNITIVE_WEAKEST:"),
            "labels": cognitive_labels,
            "weakBuckets": _pipe_list(sources, "WEAK_COGNITIVE:"),
        },
        "knowledgeFocus": knowledge_focus[:2],
        "priorityFocus": knowledge_focus[:2],
        "limitedEvidenceFocus": _pipe_list(sources, "LIMITED_EVIDENCE:"),
        "strengthFocus": strength_focus,
        "verifiedErrors": _extract_verified_errors(assessments),
        "allCognitiveNeedImprovement": bool(
            cognitive_labels
            and all(v.upper() == "NEEDS_IMPROVEMENT" for v in cognitive_labels.values())
        ),
    }

    # Only expose trend when structurally comparable AND direction is meaningful.
    if trend is not None and _trend_comparable(trend):
        direction = (trend.label or trend.status_label or "STABLE").upper()
        if direction not in {"DOWN", "UP", "STABLE"}:
            direction = "STABLE"
        if direction in {"DOWN", "UP"}:
            summary["trend"] = {
                "direction": direction,
                "comparable": True,
            }
    # comparable=false / STABLE → omit `trend` entirely (and drop TREND items below).

    if _significant_absence(attendance):
        summary["attendance"] = {"significantAbsence": True}
    # significantAbsence=false → omit field and drop ATTENDANCE from items.

    return summary


def build_overview_payload(request: ScopedInsightRequest) -> dict[str, Any]:
    """Compact OVERVIEW user payload (no writingRules / JSON exemplar)."""
    ctx = request.context
    situation = build_overview_situation_summary(request.assessments) or {}
    omit_attendance = "attendance" not in situation
    omit_trend = "trend" not in situation

    evidence_by_id = {e.evidence_id: e for e in request.evidence}
    items: list[dict[str, Any]] = []
    allowed_assessment_refs: list[str] = []
    allowed_evidence_ids: list[str] = []

    for a in request.assessments:
        dim = (a.dimension or "").upper()
        if omit_attendance and dim == "ATTENDANCE":
            continue
        if omit_trend and dim == "TREND":
            continue

        is_perf = _is_performance(a)
        evidence_id = _primary_evidence_id(a)
        if evidence_id is None and a.assessment_id in evidence_by_id:
            evidence_id = a.assessment_id

        limitations = list(a.limitations or [])
        if is_perf:
            limitations = _filter_perf_limitations(limitations)
        else:
            limitations = limitations[:6]

        row: dict[str, Any] = {
            "id": a.assessment_id,
            "evidenceId": evidence_id,
            "dimension": a.dimension,
            "label": a.label or a.status_label,
            "name": (a.display_label or a.assessment_id).strip(),
            "limitations": limitations,
            "reasonCodes": _filter_reason_codes(a, is_perf=is_perf),
        }
        items.append(row)
        allowed_assessment_refs.append(a.assessment_id)
        if evidence_id:
            allowed_evidence_ids.append(evidence_id)

    # Keep whitelist intersection with request constraints when provided.
    req_refs = set(request.constraints.allowed_assessment_refs or [])
    req_eids = set(request.constraints.allowed_evidence_ids or [])
    if req_refs:
        allowed_assessment_refs = [r for r in allowed_assessment_refs if r in req_refs]
        items = [it for it in items if it["id"] in req_refs]
    if req_eids:
        allowed_evidence_ids = [e for e in allowed_evidence_ids if e in req_eids]

    # Deduplicate evidence ids preserving order.
    seen_e: set[str] = set()
    dedup_eids: list[str] = []
    for eid in allowed_evidence_ids:
        if eid not in seen_e:
            seen_e.add(eid)
            dedup_eids.append(eid)

    rec_targets: list[str] = []
    seen_t: set[str] = set()
    for name in (
        list(request.constraints.allowed_recommendation_targets or [])
        + list(situation.get("knowledgeFocus") or [])
        + list(situation.get("priorityFocus") or [])
        + list(situation.get("strengthFocus") or [])
    ):
        text = str(name or "").strip()
        if text and text not in seen_t:
            seen_t.add(text)
            rec_targets.append(text)

    ui_strengths = _pack_ui_highlights(request.constraints.ui_strengths)
    ui_weaknesses = _pack_ui_highlights(request.constraints.ui_weaknesses)
    situation["uiStrengths"] = ui_strengths
    situation["uiWeaknesses"] = ui_weaknesses

    payload = {
        "context": {
            "scope": "OVERVIEW",
            "subject": (ctx.subject_name if ctx else None) or "Toán",
            "locale": (ctx.locale if ctx else None) or "vi-VN",
        },
        "situationSummary": situation,
        "items": items,
        "constraints": {
            "allowedAssessmentRefs": allowed_assessment_refs,
            "allowedEvidenceIds": dedup_eids,
            "allowedRecommendationTargets": rec_targets[:8],
            "allowNewLabels": False,
            # forbiddenClaims omitted from LLM pack — bans are in system prompt;
            # conditional codes remain on request for post-validate.
            "language": "vi",
            "uiStrengths": ui_strengths,
            "uiWeaknesses": ui_weaknesses,
        },
    }
    return payload


def phrase_key_for_highlight(row: dict[str, Any] | Any) -> str:
    """Stable key for 1-1 phrase matching (prefer targetRef, else assessmentId)."""
    if isinstance(row, dict):
        target = str(row.get("targetRef") or row.get("phraseKey") or "").strip()
        assessment_id = str(row.get("assessmentId") or "").strip()
    else:
        target = str(getattr(row, "target_ref", "") or "").strip()
        assessment_id = str(getattr(row, "assessment_id", "") or "").strip()
    return target if target else assessment_id


def _pack_ui_highlights(rows: list[Any] | None) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for row in rows or []:
        if hasattr(row, "model_dump"):
            data = row.model_dump(by_alias=True)
        elif isinstance(row, dict):
            data = row
        else:
            continue
        assessment_id = str(data.get("assessmentId") or "").strip()
        target_ref = str(data.get("targetRef") or "").strip()
        display_name = str(data.get("displayName") or "").strip()
        dimension = str(data.get("dimension") or "").strip()
        if not assessment_id and not target_ref and not display_name:
            continue
        phrase_key = target_ref if target_ref else assessment_id
        out.append(
            {
                "assessmentId": assessment_id,
                "targetRef": target_ref,
                "displayName": display_name,
                "dimension": dimension,
                "phraseKey": phrase_key,
            }
        )
    return out


def format_overview_user_content(payload: dict[str, Any]) -> str:
    """Turn the backend overview payload into the user message sent to the model."""

    return (
        "Hồ sơ đánh giá (Backend). Viết interpretation, explanation và recommendation "
        "theo system prompt; không tính lại số liệu; không đổi nhãn.\n\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def _word_count(text: str) -> int:
    return len([w for w in (text or "").split() if w.strip()])


def _payload_limitation_set(payload: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    for item in payload.get("items") or []:
        for lim in item.get("limitations") or []:
            out.add(str(lim))
    return out


def _payload_has_comparable_trend(payload: dict[str, Any]) -> bool:
    trend = (payload.get("situationSummary") or {}).get("trend") or {}
    return bool(trend) and trend.get("comparable") is True


_NONCOMPARABLE_TREND_LEAK_RE = re.compile(
    r"(điểm\s*số[^.!?]{0,40}(tăng|giảm))"
    r"|(xu\s*hướng\s*(tăng|giảm))"
    r"|((tăng|giảm)\s*[^.!?]{0,20}điểm)"
    r"|(chưa\s+tương\s+đương)"
    r"|(tương\s+đương\s+về\s+cấu\s+trúc)"
    r"|(chưa\s+thể\s+kết\s+luận\s+về\s+năng\s+lực)"
    r"|(so\s+sánh\s+được)",
    re.IGNORECASE,
)


def _performance_evidence_ids(payload: dict[str, Any]) -> set[str]:
    ids: set[str] = set()
    for item in payload.get("items") or []:
        if str(item.get("dimension") or "").upper() == "PERFORMANCE" and item.get(
            "evidenceId"
        ):
            ids.add(str(item["evidenceId"]))
    return ids


def _split_sentences(text: str) -> list[str]:
    raw = (text or "").strip()
    if not raw:
        return []
    return re.split(r"(?<=[.!?…])\s+", raw)


def _payload_knowledge_anchors(payload: dict[str, Any]) -> tuple[str, ...]:
    """Names from overview payload that count as concrete knowledge targets."""
    out: list[str] = []
    seen: set[str] = set()
    situation = payload.get("situationSummary") or {}
    candidates: list[Any] = list(
        (payload.get("constraints") or {}).get("allowedRecommendationTargets") or []
    )
    for key in (
        "knowledgeFocus",
        "priorityFocus",
        "strengthFocus",
        "limitedEvidenceFocus",
    ):
        candidates.extend(situation.get(key) or [])
    for item in payload.get("items") or []:
        dim = str(item.get("dimension") or "").upper()
        if (
            dim.startswith("KNOWLEDGE")
            or dim.startswith("COGNITIVE")
            or dim.startswith("ERROR")
        ):
            candidates.append(item.get("name"))
    for name in candidates:
        text = str(name or "").strip()
        key = text.casefold()
        if len(text) >= 3 and key not in seen:
            seen.add(key)
            out.append(text)
    return tuple(out)


def sentence_has_knowledge_anchor(
    sentence: str, anchors: tuple[str, ...] | list[str] | None = None
) -> bool:
    """True when the sentence names a concrete knowledge/cognitive/error target."""
    if not (sentence or "").strip():
        return False
    if _KNOWLEDGE_MARKER_RE.search(sentence):
        return True
    folded = sentence.casefold()
    for anchor in anchors or ():
        token = str(anchor or "").strip()
        if len(token) >= 3 and token.casefold() in folded:
            return True
    return False


def has_bare_advice(
    text: str, anchors: tuple[str, ...] | list[str] | None = None
) -> bool:
    """Advice phrases are forbidden only when the sentence has no knowledge target."""
    for part in _split_sentences(text):
        if _ADVICE_RE.search(part) and not sentence_has_knowledge_anchor(part, anchors):
            return True
    return False


def scrub_overview_interpretation(
    text: str, anchors: tuple[str, ...] | list[str] | None = None
) -> str:
    """Scrub bare advice; always scrub subject/invented-context/trend leaks."""
    parts = _split_sentences(text)
    if not parts:
        return (text or "").strip()
    cleaned_parts: list[str] = []
    for part in parts:
        cleaned = part
        if not sentence_has_knowledge_anchor(cleaned, anchors):
            for pattern, replacement in _ADVICE_SCRUB_REPLACEMENTS:
                cleaned = pattern.sub(replacement, cleaned)
        for pattern, replacement in _ALWAYS_SCRUB_REPLACEMENTS:
            cleaned = pattern.sub(replacement, cleaned)
        cleaned = cleaned.strip()
        if cleaned:
            cleaned_parts.append(cleaned)
    cleaned = " ".join(cleaned_parts)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,.;])", r"\1", cleaned)
    cleaned = re.sub(r"\.{2,}", ".", cleaned)
    return cleaned.strip()


def apply_overview_scrub(
    raw: LLMInsightsOutputRaw, payload: dict[str, Any] | None = None
) -> LLMInsightsOutputRaw:
    """Drop overview claims that are not backed by the supplied payload."""

    if not raw.insights:
        return raw
    item = raw.insights[0]
    anchors = _payload_knowledge_anchors(payload or {})
    scrubbed = scrub_overview_interpretation(item.interpretation or "", anchors)
    if scrubbed == (item.interpretation or ""):
        return raw
    updated = item.model_copy(update={"interpretation": scrubbed})
    lims = list(updated.limitations or [])
    if "AUTO_SCRUBBED" not in lims:
        lims.append("AUTO_SCRUBBED")
    updated = updated.model_copy(update={"limitations": lims})
    return LLMInsightsOutputRaw(insights=[updated])


def validate_insight(output: Any, payload: dict[str, Any]) -> list[str]:
    """Return validation errors for an OVERVIEW LLM output against its payload."""
    errors: list[str] = []

    raw: LLMInsightsOutputRaw | None = None
    if isinstance(output, LLMInsightsOutputRaw):
        raw = output
    elif isinstance(output, dict):
        try:
            raw = LLMInsightsOutputRaw.model_validate(output)
        except Exception as exc:  # noqa: BLE001
            return [f"JSON_SCHEMA: {exc}"]
    else:
        return ["JSON_PARSE: output must be object"]

    if len(raw.insights) != 1:
        errors.append(f"INSIGHT_COUNT: expected 1, got {len(raw.insights)}")
        return errors

    item: LLMInsightItemRaw = raw.insights[0]
    insight_type = (item.type or "").strip().upper()
    if insight_type not in _ALLOWED_TYPES:
        errors.append(f"TYPE: invalid {item.type!r}")

    explanation = (
        (item.explanation or "").strip() if isinstance(item.explanation, str) else ""
    )
    if not explanation:
        errors.append("EXPLANATION: required non-empty string")

    rec = item.normalized_recommendation()
    if rec is None or not (rec.text or "").strip():
        errors.append("RECOMMENDATION: required object with non-empty text")
    else:
        allowed_targets = list(
            (payload.get("constraints") or {}).get("allowedRecommendationTargets") or []
        )
        if allowed_targets and rec.target_ref and rec.target_ref not in allowed_targets:
            # Soft: targetRef may be empty; if set must be whitelisted.
            errors.append(f"RECOMMENDATION_TARGET_FOREIGN: {rec.target_ref}")

    allowed_eids = set(
        (payload.get("constraints") or {}).get("allowedEvidenceIds") or []
    )
    evidence_ids = list(item.evidence_ids or [])
    for eid in evidence_ids:
        if allowed_eids and eid not in allowed_eids:
            errors.append(f"EVIDENCE_FOREIGN: {eid}")

    perf_eids = _performance_evidence_ids(payload)
    if perf_eids and not (perf_eids & set(evidence_ids)):
        errors.append("EVIDENCE_MISSING_PERFORMANCE")

    words = _word_count(item.interpretation or "")
    if words < 70 or words > 130:
        errors.append(f"WORD_COUNT: {words} not in 70–130")

    text = item.interpretation or ""
    anchors = _payload_knowledge_anchors(payload)
    if has_bare_advice(text, anchors):
        errors.append("FORBIDDEN_PHRASE: bare advice without knowledge target")
    if _SUBJECT_RE.search(text):
        errors.append("FORBIDDEN_PHRASE: subject name")
    if _INVENTED_CONTEXT_RE.search(text):
        errors.append("FORBIDDEN_PHRASE: invented context")
    if _PERCENT_RE.search(text):
        errors.append("FORBIDDEN_PERCENT")
    if _INTERNAL_CODE_RE.search(text):
        errors.append("FORBIDDEN_INTERNAL_CODE")

    has_trend = _payload_has_comparable_trend(payload)
    if not has_trend and _NONCOMPARABLE_TREND_LEAK_RE.search(text):
        errors.append("TREND_LEAK: non-comparable/absent trend mentioned")

    if not has_trend:
        for lim in item.limitations or []:
            if lim.upper() in {
                "NOT_STRUCTURALLY_COMPARABLE",
                "NOT_COMPARABLE_AS_ABILITY",
                "NOT_COMPARABLE",
            }:
                errors.append(f"TREND_LIMITATION_LEAK: {lim}")

    allowed_lims = _payload_limitation_set(payload)
    for lim in item.limitations or []:
        if lim == "AUTO_SCRUBBED":
            continue
        if allowed_lims and lim not in allowed_lims:
            # Allow common aliases the system prompt names explicitly.
            if lim.upper() in {
                "SINGLE_ASSIGNMENT",
                "LIMITED_EVIDENCE",
            }:
                continue
            errors.append(f"LIMITATION_FOREIGN: {lim}")

    verified = list((payload.get("situationSummary") or {}).get("verifiedErrors") or [])
    if verified:
        if _VAGUE_ERROR_RE.search(text) and not any(
            any(k in _norm(text) for k in VERIFIED_ERROR_KEYWORDS.get(code.upper(), ()))
            for code in verified
        ):
            errors.append("VERIFIED_ERRORS_TOO_VAGUE")
        # Optional: require at least one keyword match for one verified code.
        matched = False
        for code in verified:
            keys = VERIFIED_ERROR_KEYWORDS.get(code.upper())
            if not keys:
                matched = True  # unknown code — skip hard fail
                break
            if any(_norm(k) in _norm(text) for k in keys):
                matched = True
                break
        if not matched:
            errors.append("VERIFIED_ERRORS_NO_KEYWORD")

    return errors


def _payload_ui_highlights(payload: dict[str, Any], key: str) -> list[dict[str, Any]]:
    situation = payload.get("situationSummary") or {}
    constraints = payload.get("constraints") or {}
    rows = situation.get(key)
    if not isinstance(rows, list) or not rows:
        rows = constraints.get(key)
    if not isinstance(rows, list):
        return []
    return [r for r in rows if isinstance(r, dict)]


def _ui_display_names(ui_rows: list[dict[str, Any]]) -> list[str]:
    names: list[str] = []
    for row in ui_rows:
        display = str(row.get("displayName") or "").strip()
        if not display:
            display = phrase_key_for_highlight(row)
        if display:
            names.append(display)
    return names


def synthesize_highlight_narrative(ui_rows: list[dict[str, Any]], *, kind: str) -> str:
    """Deterministic one-paragraph fallback from UI highlight display names."""
    names = _ui_display_names(ui_rows)
    if not names:
        return ""
    if len(names) == 1:
        return (
            f"Em đang thể hiện điểm mạnh ở {names[0]}."
            if kind == "strength"
            else f"Em cần tập trung cải thiện {names[0]}."
        )
    if len(names) == 2:
        joined = f"{names[0]} và {names[1]}"
    else:
        joined = ", ".join(names[:-1]) + f" và {names[-1]}"
    if kind == "strength":
        return f"Em đang thể hiện điểm mạnh trên các nội dung {joined}."
    return f"Em cần tập trung cải thiện các nội dung {joined}."


def _validate_highlight_narrative(
    *,
    label: str,
    text: str,
    ui_rows: list[dict[str, Any]],
) -> list[str]:
    """Require one natural paragraph when UI highlights exist; empty when none."""
    errors: list[str] = []
    names = _ui_display_names(ui_rows)
    if not names:
        if text:
            errors.append(f"{label}: must be empty when ui list is empty")
        return errors
    if not text:
        errors.append(f"{label}: empty while ui list has {len(names)} item(s)")
        return errors
    if _PERCENT_RE.search(text):
        errors.append(f"{label}: forbidden percent")
    # Reject robotic per-item echoes: "Em đang làm tốt ở X. Em đang làm tốt ở Y."
    robotic = re.findall(
        r"(?:em đang làm tốt ở|em cần (?:củng cố|cải thiện))\s+",
        _norm(text),
    )
    if len(robotic) >= 2:
        errors.append(
            f"{label}: must synthesize into one narrative, not echo each item"
        )
    return errors


def align_highlight_narratives(
    raw: LLMInsightsOutputRaw, payload: dict[str, Any]
) -> LLMInsightsOutputRaw:
    """Keep LLM narrative when valid; else synthesize one paragraph from UI names."""
    if not raw.insights:
        return raw
    item = raw.insights[0]
    strength_ui = _payload_ui_highlights(payload, "uiStrengths")
    weakness_ui = _payload_ui_highlights(payload, "uiWeaknesses")
    strength_text = item.normalized_narrative("strength")
    weakness_text = item.normalized_narrative("weakness")
    if _validate_highlight_narrative(
        label="strengthNarrative", text=strength_text, ui_rows=strength_ui
    ):
        strength_text = synthesize_highlight_narrative(strength_ui, kind="strength")
    if _validate_highlight_narrative(
        label="weaknessNarrative", text=weakness_text, ui_rows=weakness_ui
    ):
        weakness_text = synthesize_highlight_narrative(weakness_ui, kind="weakness")
    updated = item.model_copy(
        update={
            "strength_narrative": strength_text,
            "weakness_narrative": weakness_text,
        }
    )
    return LLMInsightsOutputRaw(insights=[updated])


def validate_highlights_insight(
    output: LLMInsightsOutputRaw | dict[str, Any], payload: dict[str, Any]
) -> list[str]:
    """Validate HIGHLIGHTS narratives only (knowledge-style: no overview rules)."""
    errors: list[str] = []
    raw: LLMInsightsOutputRaw | None = None
    if isinstance(output, LLMInsightsOutputRaw):
        raw = output
    elif isinstance(output, dict):
        try:
            raw = LLMInsightsOutputRaw.model_validate(output)
        except Exception as exc:  # noqa: BLE001
            return [f"JSON_SCHEMA: {exc}"]
    else:
        return ["JSON_PARSE: output must be object"]

    if len(raw.insights) != 1:
        return [f"INSIGHT_COUNT: expected 1, got {len(raw.insights)}"]

    item = raw.insights[0]
    errors.extend(
        _validate_highlight_narrative(
            label="strengthNarrative",
            text=item.normalized_narrative("strength"),
            ui_rows=_payload_ui_highlights(payload, "uiStrengths"),
        )
    )
    errors.extend(
        _validate_highlight_narrative(
            label="weaknessNarrative",
            text=item.normalized_narrative("weakness"),
            ui_rows=_payload_ui_highlights(payload, "uiWeaknesses"),
        )
    )
    return errors


def build_highlights_payload(request: ScopedInsightRequest) -> dict[str, Any]:
    """Minimal pack for HIGHLIGHTS — only UI strength/weakness lists."""
    constraints = request.constraints
    ui_strengths = _pack_ui_highlights(constraints.ui_strengths)
    ui_weaknesses = _pack_ui_highlights(constraints.ui_weaknesses)
    return {
        "context": {
            "scope": "HIGHLIGHTS",
            "locale": "vi-VN",
        },
        "situationSummary": {
            "uiStrengths": ui_strengths,
            "uiWeaknesses": ui_weaknesses,
        },
        "constraints": {
            "uiStrengths": ui_strengths,
            "uiWeaknesses": ui_weaknesses,
            "language": "vi",
        },
        "writingRules": [
            "Gộp toàn bộ uiStrengths thành một strengthNarrative; uiWeaknesses thành một weaknessNarrative.",
            'Không lặp từng mục thành câu riêng; không KPI/%; list rỗng → "".',
        ],
    }


def recover_overview_output(
    raw: LLMInsightsOutputRaw, payload: dict[str, Any]
) -> tuple[LLMInsightsOutputRaw | None, list[str]]:
    """Try scrub-then-validate so we keep LLM content instead of dropping to INSUFFICIENT."""
    scrubbed = apply_overview_scrub(raw, payload)
    errors = validate_insight(scrubbed, payload)
    if not errors:
        return scrubbed, []
    # Scrub may shorten the paragraph; allow a slightly lower floor after AUTO_SCRUBBED.
    remaining = [
        e
        for e in errors
        if not (
            e.startswith("WORD_COUNT:")
            and scrubbed.insights
            and 50 <= _word_count(scrubbed.insights[0].interpretation or "") <= 130
        )
    ]
    if not remaining:
        return scrubbed, []
    return None, remaining
