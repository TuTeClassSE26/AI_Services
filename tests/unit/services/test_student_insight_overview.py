"""Overview payload packing + validate_insight fixtures (4 hồ sơ)."""

from __future__ import annotations

from app.schemas.student_insight import ScopedInsightRequest
from app.services.student_insight_overview import (
    build_overview_payload,
    validate_insight,
)


def _pad(text: str, *, min_words: int = 75) -> str:
    """Pad interpretation to satisfy 70–130 word gate without forbidden phrases."""
    filler = (
        " Kết quả này phản ánh đúng hồ sơ đánh giá hiện có của em trong giai đoạn gần đây"
        " và chỉ mô tả thực trạng dựa trên các bài đã hoàn thành."
    )
    out = text.strip()
    while len(out.split()) < min_words:
        out = (out + filler).strip()
    return out


def _rec(
    text: str = "Củng cố các nội dung còn hạn chế trong hồ sơ.", target: str = ""
) -> dict:
    return {"targetRef": target, "text": text}


def _explain(
    text: str = "Nhận xét bám các assessment và evidence đã cung cấp trong hồ sơ.",
) -> str:
    return text


def _weak_critical_broad_request() -> ScopedInsightRequest:
    return ScopedInsightRequest.model_validate(
        {
            "scope": "OVERVIEW",
            "assessments": [
                {
                    "assessmentId": "A8",
                    "displayLabel": "Học lực còn nhiều lỗ hổng kiến thức nền; yếu trên nhiều chương.",
                    "dimension": "PERFORMANCE",
                    "status": "EVALUATED",
                    "label": "Kém",
                    "reasonCodes": [
                        "SEVERITY:CRITICAL",
                        "WEAKNESS_SCOPE:BROAD",
                        "WEAK_CHAPTER_COUNT:3",
                        "COGNITIVE_STRONGEST:Nhận biết",
                        "COGNITIVE_WEAKEST:Thông hiểu",
                        "COGNITIVE_ORDER_STRONG_TO_WEAK:Nhận biết|Vận dụng|Thông hiểu",
                        "COGNITIVE_LABELS:Nhận biết:NEEDS_IMPROVEMENT|Vận dụng:NEEDS_IMPROVEMENT|Thông hiểu:NEEDS_IMPROVEMENT",
                        "WEAK_COGNITIVE:Thông hiểu|Vận dụng",
                    ],
                    "limitations": ["NO_STRENGTH_HIGHLIGHTS"],
                    "evidenceIds": ["E8"],
                },
                {
                    "assessmentId": "A5",
                    "displayLabel": "Nhận biết",
                    "dimension": "COGNITIVE",
                    "label": "NEEDS_IMPROVEMENT",
                    "evidenceIds": ["E5"],
                },
                {
                    "assessmentId": "A6",
                    "displayLabel": "Thông hiểu",
                    "dimension": "COGNITIVE",
                    "label": "NEEDS_IMPROVEMENT",
                    "evidenceIds": ["E6"],
                },
                {
                    "assessmentId": "A4",
                    "displayLabel": "Vận dụng",
                    "dimension": "COGNITIVE",
                    "label": "NEEDS_IMPROVEMENT",
                    "evidenceIds": ["E4"],
                },
                {
                    "assessmentId": "A7",
                    "displayLabel": "Lỗi tự luận đã xác nhận",
                    "dimension": "ERROR:ESSAY",
                    "status": "EVALUATED",
                    "label": "EVALUATED",
                    "reasonCodes": [
                        "VERIFIED_CODE:FACTORISATION_ERROR",
                        "VERIFIED_CODE:MISSING_DOMAIN_CONDITION",
                        "VERIFIED_CODE:UNJUSTIFIED_CONCLUSION",
                    ],
                    "evidenceIds": ["E7"],
                },
                {
                    "assessmentId": "A2",
                    "displayLabel": "Chương 3: Căn thức",
                    "dimension": "KNOWLEDGE",
                    "label": "NEEDS_IMPROVEMENT",
                    "evidenceIds": ["E2"],
                },
                {
                    "assessmentId": "A3",
                    "displayLabel": "Chương 4: Hệ thức lượng trong tam giác vuông",
                    "dimension": "KNOWLEDGE",
                    "label": "NEEDS_IMPROVEMENT",
                    "limitations": ["SINGLE_ASSIGNMENT"],
                    "evidenceIds": ["E3"],
                },
                {
                    "assessmentId": "A9",
                    "displayLabel": "Xu hướng điểm",
                    "dimension": "TREND",
                    "label": "STABLE",
                    "reasonCodes": ["NOT_COMPARABLE_AS_ABILITY"],
                    "evidenceIds": ["E9"],
                },
                {
                    "assessmentId": "A10",
                    "displayLabel": "Chuyên cần",
                    "dimension": "ATTENDANCE",
                    "label": "GOOD",
                    "reasonCodes": ["ATTENDANCE_OK", "RATE:100"],
                    "evidenceIds": ["E10"],
                },
            ],
            "evidence": [
                {"evidenceId": eid, "type": "X", "summary": eid}
                for eid in ["E8", "E5", "E6", "E4", "E7", "E2", "E3", "E9", "E10"]
            ],
            "constraints": {
                "allowedAssessmentRefs": [
                    "A8",
                    "A5",
                    "A6",
                    "A4",
                    "A7",
                    "A2",
                    "A3",
                    "A9",
                    "A10",
                ],
                "allowedEvidenceIds": [
                    "E8",
                    "E5",
                    "E6",
                    "E4",
                    "E7",
                    "E2",
                    "E3",
                    "E9",
                    "E10",
                ],
                "forbiddenClaims": ["NOT_COMPARABLE_AS_ABILITY"],
            },
        }
    )


def _strong_with_down_trend_request() -> ScopedInsightRequest:
    return ScopedInsightRequest.model_validate(
        {
            "scope": "OVERVIEW",
            "assessments": [
                {
                    "assessmentId": "A7",
                    "displayLabel": "Kết quả học tập ở mức khá",
                    "dimension": "PERFORMANCE",
                    "label": "Khá",
                    "reasonCodes": ["SEVERITY:MODERATE", "WEAKNESS_SCOPE:FOCUSED"],
                    "limitations": [],
                    "evidenceIds": ["E7"],
                },
                {
                    "assessmentId": "A3",
                    "displayLabel": "Nhận biết",
                    "dimension": "COGNITIVE",
                    "label": "GOOD",
                    "evidenceIds": ["E3"],
                },
                {
                    "assessmentId": "A4",
                    "displayLabel": "Thông hiểu",
                    "dimension": "COGNITIVE",
                    "label": "GOOD",
                    "evidenceIds": ["E4"],
                },
                {
                    "assessmentId": "A2",
                    "displayLabel": "Vận dụng",
                    "dimension": "COGNITIVE",
                    "label": "NEEDS_IMPROVEMENT",
                    "evidenceIds": ["E2"],
                },
                {
                    "assessmentId": "A5",
                    "displayLabel": "Lỗi đã xác nhận",
                    "dimension": "ERROR:ESSAY",
                    "status": "EVALUATED",
                    "reasonCodes": [
                        "VERIFIED_CODE:TRANSPOSE_SIGN_ERROR",
                        "VERIFIED_CODE:DISTRIBUTIVE_PROPERTY_ERROR",
                    ],
                    "evidenceIds": ["E5"],
                },
                {
                    "assessmentId": "A6",
                    "displayLabel": "Phương trình tích và phương trình chứa ẩn ở mẫu",
                    "dimension": "KNOWLEDGE",
                    "label": "NEEDS_IMPROVEMENT",
                    "evidenceIds": ["E6"],
                },
                {
                    "assessmentId": "A8",
                    "displayLabel": "Xu hướng điểm",
                    "dimension": "TREND",
                    "label": "DOWN",
                    "reasonCodes": ["NOT_STRUCTURALLY_COMPARABLE"],
                    "limitations": ["NOT_STRUCTURALLY_COMPARABLE"],
                    "evidenceIds": ["E8"],
                },
            ],
            "evidence": [
                {"evidenceId": eid, "type": "X", "summary": eid}
                for eid in ["E7", "E3", "E4", "E2", "E5", "E6", "E8"]
            ],
            "constraints": {
                "allowedAssessmentRefs": ["A7", "A3", "A4", "A2", "A5", "A6", "A8"],
                "allowedEvidenceIds": ["E7", "E3", "E4", "E2", "E5", "E6", "E8"],
                "forbiddenClaims": ["NOT_COMPARABLE_AS_ABILITY"],
            },
        }
    )


def _excellent_no_error_request() -> ScopedInsightRequest:
    return ScopedInsightRequest.model_validate(
        {
            "scope": "OVERVIEW",
            "assessments": [
                {
                    "assessmentId": "A1",
                    "displayLabel": "Kết quả học tập vững trên các nội dung đã đánh giá",
                    "dimension": "PERFORMANCE",
                    "label": "Giỏi",
                    "reasonCodes": ["SEVERITY:LOW", "WEAKNESS_SCOPE:FOCUSED"],
                    "evidenceIds": ["E1"],
                },
                {
                    "assessmentId": "A2",
                    "displayLabel": "Nhận biết",
                    "dimension": "COGNITIVE",
                    "label": "GOOD",
                    "evidenceIds": ["E2"],
                },
                {
                    "assessmentId": "A3",
                    "displayLabel": "Thông hiểu",
                    "dimension": "COGNITIVE",
                    "label": "GOOD",
                    "evidenceIds": ["E3"],
                },
                {
                    "assessmentId": "A4",
                    "displayLabel": "Vận dụng",
                    "dimension": "COGNITIVE",
                    "label": "GOOD",
                    "evidenceIds": ["E4"],
                },
            ],
            "evidence": [
                {"evidenceId": eid, "type": "X", "summary": eid}
                for eid in ["E1", "E2", "E3", "E4"]
            ],
            "constraints": {
                "allowedAssessmentRefs": ["A1", "A2", "A3", "A4"],
                "allowedEvidenceIds": ["E1", "E2", "E3", "E4"],
                "forbiddenClaims": [],
            },
        }
    )


def _insufficient_request() -> ScopedInsightRequest:
    return ScopedInsightRequest.model_validate(
        {
            "scope": "OVERVIEW",
            "assessments": [
                {
                    "assessmentId": "A1",
                    "displayLabel": "Chỉ có một bài đánh giá cơ bản",
                    "dimension": "PERFORMANCE",
                    "label": "NEEDS_IMPROVEMENT",
                    "reasonCodes": ["SEVERITY:MODERATE", "WEAKNESS_SCOPE:FOCUSED"],
                    "limitations": ["SINGLE_ASSIGNMENT", "LIMITED_EVIDENCE"],
                    "evidenceIds": ["E1"],
                }
            ],
            "evidence": [
                {"evidenceId": "E1", "type": "PERFORMANCE_RESULT", "summary": "Một bài"}
            ],
            "constraints": {
                "allowedAssessmentRefs": ["A1"],
                "allowedEvidenceIds": ["E1"],
                "forbiddenClaims": [],
            },
        }
    )


def test_payload_compact_shape_drops_attendance_when_ok():
    payload = build_overview_payload(_weak_critical_broad_request())
    assert "writingRules" not in payload
    assert "assessments" not in payload
    assert "evidence" not in payload
    assert "timeRange" not in payload["context"]
    assert "assessmentPolicyVersion" not in payload["context"]
    assert payload["constraints"]["allowedRecommendationTargets"]
    assert payload["situationSummary"]["uiStrengths"] == []
    assert payload["situationSummary"]["uiWeaknesses"] == []
    assert payload["constraints"]["uiStrengths"] == []
    assert payload["constraints"]["uiWeaknesses"] == []
    dims = {it["dimension"] for it in payload["items"]}
    assert "ATTENDANCE" not in dims
    assert "attendance" not in payload["situationSummary"]
    assert payload["situationSummary"]["verifiedErrors"] == [
        "FACTORISATION_ERROR",
        "MISSING_DOMAIN_CONDITION",
        "UNJUSTIFIED_CONCLUSION",
    ]
    # Non-comparable trend must be omitted entirely from the LLM pack.
    assert "trend" not in payload["situationSummary"]
    assert "TREND" not in dims


def test_highlights_payload_and_narrative_validation():
    from app.schemas.student_insight import ScopedInsightRequest
    from app.services.student_insight_overview import (
        align_highlight_narratives,
        build_highlights_payload,
        validate_highlights_insight,
    )

    base = _strong_with_down_trend_request()
    data = base.model_dump(by_alias=True)
    data["scope"] = "HIGHLIGHTS"
    data["constraints"]["uiStrengths"] = [
        {
            "assessmentId": "A3",
            "targetRef": "RECOGNIZE",
            "displayName": "Kiến thức nhận biết",
            "dimension": "COGNITIVE",
        },
        {
            "assessmentId": "A4",
            "targetRef": "UNDERSTAND",
            "displayName": "Khả năng thông hiểu",
            "dimension": "COGNITIVE",
        },
    ]
    data["constraints"]["uiWeaknesses"] = [
        {
            "assessmentId": "A6",
            "targetRef": "cd.toan.9.ch01.b01.k03",
            "displayName": "Giải phương trình tích",
            "dimension": "KNOWLEDGE",
        }
    ]
    request = ScopedInsightRequest.model_validate(data)
    payload = build_highlights_payload(request)
    assert payload["situationSummary"]["uiStrengths"][0]["phraseKey"] == "RECOGNIZE"
    assert (
        payload["situationSummary"]["uiWeaknesses"][0]["phraseKey"]
        == "cd.toan.9.ch01.b01.k03"
    )

    bad = {
        "insights": [
            {
                "insightId": "INS-1",
                "type": "STRENGTH",
                "interpretation": "stub",
                "explanation": "",
                "recommendation": {"targetRef": "", "text": ""},
                "evidenceIds": [],
                "limitations": [],
                "strengthNarrative": "",
                "weaknessNarrative": "",
            }
        ]
    }
    assert any(
        "strengthNarrative" in e for e in validate_highlights_insight(bad, payload)
    )

    robotic = {
        "insights": [
            {
                "insightId": "INS-1",
                "type": "STRENGTH",
                "interpretation": "stub",
                "explanation": "",
                "recommendation": {"targetRef": "", "text": ""},
                "evidenceIds": [],
                "limitations": [],
                "strengthNarrative": (
                    "Em đang làm tốt ở Kiến thức nhận biết. "
                    "Em đang làm tốt ở Khả năng thông hiểu."
                ),
                "weaknessNarrative": "Em cần cải thiện giải phương trình tích.",
            }
        ]
    }
    assert any("synthesize" in e for e in validate_highlights_insight(robotic, payload))

    good = {
        "insights": [
            {
                "insightId": "INS-1",
                "type": "STRENGTH",
                "interpretation": "stub",
                "explanation": "",
                "recommendation": {"targetRef": "", "text": ""},
                "evidenceIds": [],
                "limitations": [],
                "strengthNarrative": (
                    "Em đang nắm vững kiến thức nhận biết và khả năng thông hiểu, "
                    "tạo nền tảng tốt cho các bài khó hơn."
                ),
                "weaknessNarrative": (
                    "Em cần tập trung cải thiện giải phương trình tích."
                ),
            }
        ]
    }
    assert validate_highlights_insight(good, payload) == []

    from app.schemas.student_insight import LLMInsightsOutputRaw

    aligned = align_highlight_narratives(
        LLMInsightsOutputRaw.model_validate(bad), payload
    )
    assert validate_highlights_insight(aligned, payload) == []
    assert "nhận biết" in (aligned.insights[0].strength_narrative or "").lower()


def test_profile_weak_critical_broad_validate_type():
    payload = build_overview_payload(_weak_critical_broad_request())
    interpretation = _pad(
        "Kết quả học tập hiện còn rất thấp, với lỗ hổng kiến thức trải rộng trên nhiều chương. "
        "Ở các mức tư duy, em xử lý được phần nào những câu nhận biết, nhưng thông hiểu là mức yếu nhất "
        "và vận dụng cũng chưa vững. Qua các bài làm, em sai khi phân tích đa thức thành nhân tử, "
        "thiếu điều kiện xác định và đưa ra kết luận chưa đủ căn cứ. Căn thức là nội dung có nhiều "
        "bằng chứng về khó khăn; hệ thức lượng trong tam giác vuông mới có một bài đánh giá."
    )
    output = {
        "insights": [
            {
                "insightId": "INS-1",
                "type": "WEAKNESS",
                "interpretation": interpretation,
                "explanation": _explain(
                    "Dựa trên kết quả tổng thể yếu diện rộng, cả ba mức tư duy còn hạn chế và các lỗi đã xác nhận."
                ),
                "recommendation": _rec(
                    "Ưu tiên củng cố Căn thức và rà lại thao tác phân tích nhân tử, điều kiện xác định.",
                    "Chương 3: Căn thức",
                ),
                "evidenceIds": ["E8", "E5", "E6", "E4", "E7", "E2", "E3"],
                "limitations": ["SINGLE_ASSIGNMENT"],
            }
        ]
    }
    errors = validate_insight(output, payload)
    assert errors == []
    assert output["insights"][0]["type"] == "WEAKNESS"


def test_profile_strong_down_trend_validate_type():
    payload = build_overview_payload(_strong_with_down_trend_request())
    assert payload["situationSummary"]["strengthFocus"] == ["Nhận biết", "Thông hiểu"]
    assert "trend" not in payload["situationSummary"]
    assert "TREND" not in {it["dimension"] for it in payload["items"]}
    interpretation = _pad(
        "Kết quả học tập ở mức khá: em nắm chắc các câu nhận biết và thông hiểu, còn vận dụng là mức yếu hơn rõ rệt. "
        "Qua các bài làm, em còn đổi dấu sai khi chuyển vế và áp dụng tính chất phân phối chưa đúng. "
        "Giải phương trình tích và phương trình chứa ẩn ở mẫu là nội dung em còn gặp nhiều khó khăn."
    )
    output = {
        "insights": [
            {
                "insightId": "INS-1",
                "type": "STRENGTH",
                "interpretation": interpretation,
                "explanation": _explain(),
                "recommendation": _rec(),
                "evidenceIds": ["E7", "E3", "E4", "E2", "E5", "E6"],
                "limitations": [],
            }
        ]
    }
    assert validate_insight(output, payload) == []
    assert output["insights"][0]["type"] == "STRENGTH"


def test_noncomparable_trend_leak_is_rejected_then_scrubbed():
    from app.schemas.student_insight import LLMInsightsOutputRaw
    from app.services.student_insight_overview import recover_overview_output

    payload = build_overview_payload(_strong_with_down_trend_request())
    text = _pad(
        "Kết quả học tập ở mức khá, em nắm chắc nhận biết và thông hiểu, vận dụng còn yếu hơn. "
        "Qua bài làm, em còn đổi dấu sai khi chuyển vế và áp dụng tính chất phân phối chưa đúng. "
        "Giải phương trình tích là nội dung em còn gặp nhiều khó khăn. "
        "Điểm số các bài gần đây có giảm, nhưng các bài chưa tương đương về cấu trúc nên chưa thể kết luận về năng lực."
    )
    raw = LLMInsightsOutputRaw.model_validate(
        {
            "insights": [
                {
                    "insightId": "INS-1",
                    "type": "STRENGTH",
                    "interpretation": text,
                    "explanation": _explain(),
                    "recommendation": _rec(),
                    "evidenceIds": ["E7", "E3", "E4", "E2", "E5", "E6"],
                    "limitations": [],
                }
            ]
        }
    )
    assert any("TREND_LEAK" in e for e in validate_insight(raw, payload))
    recovered, errors = recover_overview_output(raw, payload)
    assert errors == []
    assert recovered is not None
    interp = recovered.insights[0].interpretation.casefold()
    assert "tương đương" not in interp
    assert "điểm số các bài gần đây có giảm" not in interp


def test_profile_excellent_no_error_validate_type():
    payload = build_overview_payload(_excellent_no_error_request())
    assert payload["situationSummary"]["verifiedErrors"] == []
    assert set(payload["situationSummary"]["strengthFocus"]) == {
        "Nhận biết",
        "Thông hiểu",
        "Vận dụng",
    }
    interpretation = _pad(
        "Kết quả học tập của em đang ở mức vững trên các nội dung đã được đánh giá. "
        "Em xử lý tốt các câu nhận biết, giải thích bản chất ở mức thông hiểu và vận dụng kiến thức "
        "vào các bài thuộc phạm vi đã kiểm tra một cách ổn định. Hồ sơ hiện không ghi nhận lỗi tự luận "
        "đã xác nhận và cũng không cho thấy khoảng trống kiến thức nổi bật."
    )
    output = {
        "insights": [
            {
                "insightId": "INS-1",
                "type": "STRENGTH",
                "interpretation": interpretation,
                "explanation": _explain(),
                "recommendation": _rec(),
                "evidenceIds": ["E1", "E2", "E3", "E4"],
                "limitations": [],
            }
        ]
    }
    assert validate_insight(output, payload) == []
    assert output["insights"][0]["type"] == "STRENGTH"


def test_profile_insufficient_validate_type():
    payload = build_overview_payload(_insufficient_request())
    interpretation = _pad(
        "Em mới hoàn thành một bài đánh giá cơ bản. Hiện chưa đủ dữ liệu để nhận xét chắc chắn về mức độ "
        "nắm kiến thức hay khả năng vận dụng trên các dạng bài khác nhau trong cùng chủ đề. "
        "Các nhận định sâu hơn sẽ phụ thuộc vào thêm bằng chứng từ các bài đánh giá tiếp theo trong hồ sơ."
    )
    # Avoid forbidden "nên" from the MD example.
    assert "nên" not in interpretation.casefold()
    output = {
        "insights": [
            {
                "insightId": "INS-1",
                "type": "INSUFFICIENT",
                "interpretation": interpretation,
                "explanation": _explain(),
                "recommendation": _rec(),
                "evidenceIds": ["E1"],
                "limitations": ["SINGLE_ASSIGNMENT"],
            }
        ]
    }
    assert validate_insight(output, payload) == []
    assert output["insights"][0]["type"] == "INSUFFICIENT"


def test_validate_insight_rejects_bare_advice_and_percent():
    payload = build_overview_payload(_excellent_no_error_request())
    bad = {
        "insights": [
            {
                "insightId": "INS-1",
                "type": "STRENGTH",
                "interpretation": _pad(
                    "Em học toán khá tốt với tỷ lệ 85%. Em cần cải thiện thêm trong thời gian tới."
                ),
                "explanation": _explain(),
                "recommendation": _rec(),
                "evidenceIds": ["E1"],
                "limitations": [],
            }
        ]
    }
    errors = validate_insight(bad, payload)
    assert any(e.startswith("FORBIDDEN") for e in errors)


def test_validate_insight_allows_advice_with_knowledge_target():
    payload = build_overview_payload(_strong_with_down_trend_request())
    good = {
        "insights": [
            {
                "insightId": "INS-1",
                "type": "STRENGTH",
                "interpretation": _pad(
                    "Kết quả học tập ở mức khá, em nắm chắc nhận biết và thông hiểu, vận dụng còn yếu hơn. "
                    "Qua bài làm, em còn đổi dấu sai khi chuyển vế và áp dụng tính chất phân phối chưa đúng. "
                    "Nội dung chương 1 về phương trình là nơi em cần chú ý nhiều hơn."
                ),
                "explanation": _explain(),
                "recommendation": _rec(),
                "evidenceIds": ["E7", "E3", "E4", "E2", "E5", "E6"],
                "limitations": [],
            }
        ]
    }
    assert validate_insight(good, payload) == []


def test_recover_keeps_knowledge_tied_advice():
    from app.schemas.student_insight import LLMInsightsOutputRaw
    from app.services.student_insight_overview import recover_overview_output

    payload = build_overview_payload(_strong_with_down_trend_request())
    text = _pad(
        "Kết quả học tập ở mức khá, em nắm chắc nhận biết và thông hiểu, vận dụng còn yếu hơn. "
        "Qua bài làm, em còn đổi dấu sai khi chuyển vế và áp dụng tính chất phân phối chưa đúng. "
        "Nội dung chương 1 về phương trình là nơi em cần chú ý nhiều hơn."
    )
    raw = LLMInsightsOutputRaw.model_validate(
        {
            "insights": [
                {
                    "insightId": "INS-1",
                    "type": "STRENGTH",
                    "interpretation": text,
                    "explanation": _explain(),
                    "recommendation": _rec(),
                    "evidenceIds": ["E7", "E3", "E4", "E2", "E5", "E6"],
                    "limitations": [],
                }
            ]
        }
    )
    recovered, errors = recover_overview_output(raw, payload)
    assert errors == []
    assert recovered is not None
    assert "cần chú ý" in recovered.insights[0].interpretation.casefold()
    assert "phương trình" in recovered.insights[0].interpretation.casefold()
