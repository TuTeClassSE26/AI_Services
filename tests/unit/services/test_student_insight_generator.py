"""Guardrail tests for the scoped AI insight generator (AS-AI-*)."""

import asyncio
from unittest.mock import MagicMock

from app.schemas.student_insight import (
    AIAssessmentRef,
    AIInsightConstraints,
    AIInsightScope,
    AIInsightStatus,
    AIInsightType,
    LLMInsightItemRaw,
    LLMInsightsOutputRaw,
    ScopedInsightRequest,
)  # AIAssessmentRef used by overview synthesis tests
from app.services.student_insight_generator import StudentInsightGenerator


def _generator() -> StudentInsightGenerator:
    client = MagicMock()
    return StudentInsightGenerator(openai_client=client)


def _constraints(**kwargs) -> AIInsightConstraints:
    base = dict(
        allowedAssessmentRefs=["A-1"],
        allowedEvidenceIds=["E-1", "E-2"],
        allowedRecommendationTargets=["Phân số"],
        forbiddenClaims=[],
    )
    base.update(kwargs)
    return AIInsightConstraints.model_validate(base)


def _raw(**kwargs) -> LLMInsightsOutputRaw:
    item = dict(
        insight_id="INS-1",
        assessment_ref="A-1",
        type="STRENGTH",
        interpretation="Em làm tốt phần phân số.",
        explanation=None,
        evidence_ids=["E-1"],
        recommendation=None,
    )
    item.update(kwargs)
    return LLMInsightsOutputRaw(insights=[LLMInsightItemRaw(**item)])


def test_valid_insight_is_kept():
    out = _generator()._validate_and_sanitize(_raw(), _constraints())
    assert len(out) == 1
    assert out[0].type == AIInsightType.STRENGTH
    assert out[0].evidence_ids == ["E-1"]


def test_as_ai_01_foreign_assessment_ref_dropped():
    out = _generator()._validate_and_sanitize(
        _raw(assessment_ref="A-999"), _constraints()
    )
    assert out == []


def test_evidence_ids_filtered_to_allowed():
    out = _generator()._validate_and_sanitize(
        _raw(evidence_ids=["E-1", "E-FOREIGN"]), _constraints()
    )
    assert out[0].evidence_ids == ["E-1"]


def test_as_ai_02_recommendation_outside_whitelist_cleared():
    out = _generator()._validate_and_sanitize(
        _raw(recommendation="Ôn lại Hình học không gian nâng cao."), _constraints()
    )
    assert len(out) == 1
    assert out[0].recommendation is None


def test_recommendation_with_allowed_target_kept():
    rec = "Luyện thêm phân số cùng mẫu."
    out = _generator()._validate_and_sanitize(_raw(recommendation=rec), _constraints())
    assert out[0].recommendation is not None
    assert out[0].recommendation.text == rec


def test_recommendation_object_with_foreign_target_cleared():
    out = _generator()._validate_and_sanitize(
        _raw(recommendation={"targetRef": "FOREIGN", "text": "Ôn thêm."}),
        _constraints(),
    )
    # Keep advice text; unknown targetRef is blanked instead of dropping the field.
    assert out[0].recommendation is not None
    assert out[0].recommendation.text == "Ôn thêm."
    assert out[0].recommendation.target_ref == ""


def test_invent_weakness_forbidden_rewrites_overview():
    out = _generator()._validate_and_sanitize(
        _raw(type="WEAKNESS", interpretation="Em cần cải thiện phần vận dụng."),
        _constraints(forbiddenClaims=["INVENT_WEAKNESS"]),
        scope=AIInsightScope.OVERVIEW,
    )
    assert out[0].type == AIInsightType.STRENGTH
    assert "không phát hiện điểm cần cải thiện" in out[0].interpretation.casefold()
    assert out[0].recommendation is None


def test_improvement_type_normalized_to_weakness():
    out = _generator()._validate_and_sanitize(
        _raw(type="IMPROVEMENT", interpretation="Em cần củng cố kiến thức này."),
        _constraints(),
    )
    assert out[0].type == AIInsightType.WEAKNESS


def test_attendance_soften_clause_is_stripped():
    out = _generator()._validate_and_sanitize(
        _raw(
            interpretation=(
                "Em đang học còn yếu và cần củng cố phương trình tích. "
                "Em đã đi học đầy đủ, điều này rất tốt và sẽ giúp em nắm vững kiến thức hơn."
            )
        ),
        _constraints(
            forbiddenClaims=["SOFTEN_WITH_ATTENDANCE", "ATTITUDE_FROM_ATTENDANCE"]
        ),
        scope=AIInsightScope.OVERVIEW,
    )
    assert "rất tốt" not in out[0].interpretation.casefold()
    assert "nắm vững kiến thức hơn" not in out[0].interpretation.casefold()


def test_overview_kpi_dump_is_rewritten_to_pedagogy():
    assessments = [
        AIAssessmentRef(
            assessmentId="PERFORMANCE:OVERALL",
            displayLabel="Kết quả tổng thể thuộc mức Kém",
            dimension="PERFORMANCE",
            label="Kém",
        ),
        AIAssessmentRef(
            assessmentId="KNOWLEDGE:k1",
            displayLabel="Phương trình tích",
            dimension="KNOWLEDGE",
            label="NEEDS_IMPROVEMENT",
        ),
    ]
    out = _generator()._validate_and_sanitize(
        _raw(
            interpretation=(
                "Em có điểm trung bình 3/10, xếp loại Kém. "
                "Điểm số giảm Δ -1.1/10 và chuyên cần 100%."
            )
        ),
        _constraints(allowedEvidenceIds=["AGG:KNOWLEDGE:k1"]),
        scope=AIInsightScope.OVERVIEW,
        assessments=assessments,
    )
    assert out[0].type == AIInsightType.WEAKNESS
    assert "3/10" not in out[0].interpretation
    assert "100%" not in out[0].interpretation
    assert "Phương trình tích" in out[0].interpretation
    assert "KPI_DUMP_REWRITTEN" in out[0].limitations


def test_overview_prompt_is_structured_contract_without_identity_guids():
    request = ScopedInsightRequest.model_validate(
        {
            "scope": "OVERVIEW",
            "context": {
                "scope": "OVERVIEW",
                "classId": "11111111-1111-1111-1111-111111111111",
                "studentId": "22222222-2222-2222-2222-222222222222",
                "subjectId": "33333333-3333-3333-3333-333333333333",
                "subjectName": "Toán",
                "locale": "vi-VN",
                "policyVersion": "1.0",
            },
            "assessments": [
                {
                    "assessmentId": "PERFORMANCE:OVERALL",
                    "displayLabel": "Kết quả học tập còn yếu rõ (mức Kém)",
                    "dimension": "PERFORMANCE",
                    "status": "EVALUATED",
                    "label": "Kém",
                    "evidenceIds": ["E:PERFORMANCE:OVERALL"],
                },
                {
                    "assessmentId": "KNOWLEDGE:k1",
                    "displayLabel": "Phương trình tích",
                    "dimension": "KNOWLEDGE",
                    "status": "EVALUATED",
                    "label": "NEEDS_IMPROVEMENT",
                    "evidenceIds": ["E:KNOWLEDGE:k1"],
                },
            ],
            "evidence": [
                {
                    "evidenceId": "E:PERFORMANCE:OVERALL",
                    "type": "PERFORMANCE_RESULT",
                    "summary": "Kết quả tổng thể trong kỳ",
                    "achievementRate": 0.4,
                    "questionCount": 12,
                    "assignmentCount": 3,
                },
                {
                    "evidenceId": "E:KNOWLEDGE:k1",
                    "type": "KNOWLEDGE_RESULT",
                    "summary": "Phương trình tích",
                    "achievementRate": 0.3,
                    "questionCount": 3,
                },
            ],
            "constraints": {
                "allowedAssessmentRefs": ["PERFORMANCE:OVERALL", "KNOWLEDGE:k1"],
                "allowedEvidenceIds": ["E:PERFORMANCE:OVERALL", "E:KNOWLEDGE:k1"],
                "allowedRecommendationTargets": ["Phương trình tích"],
                "forbiddenClaims": [
                    "ATTITUDE_FROM_ATTENDANCE",
                    "SOFTEN_WITH_ATTENDANCE",
                ],
            },
        }
    )
    user = _generator()._build_overview_user_content(request)
    assert '"items"' in user
    assert '"assessments"' not in user
    assert '"evidence"' not in user
    assert '"writingRules"' not in user
    assert '"timeRange"' not in user
    assert '"assessmentPolicyVersion"' not in user
    assert '"constraints"' in user
    assert '"situationSummary"' in user
    assert "Phương trình tích" in user
    assert "JSON: {" not in user
    assert "11111111-1111-1111-1111-111111111111" not in user
    assert "22222222-2222-2222-2222-222222222222" not in user
    assert "không tính lại số liệu" in user.casefold()
    assert "điều này cho thấy" not in user
    assert "CẤM dùng chuyên cần" not in user


def test_overview_system_prompt_requires_single_insight():
    request = ScopedInsightRequest(scope=AIInsightScope.OVERVIEW, assessments=[])
    messages = _generator()._build_messages(request)
    system = messages[0]["content"]
    assert "MỘT đoạn nhận xét tổng quan" in system
    assert "cognitiveProfile" in system
    assert "openingHint" in system
    assert "KHÔNG nhắc tên môn học" in system
    assert "recommendation" in system


def test_overview_situation_summary_extracts_breadth():
    request = ScopedInsightRequest.model_validate(
        {
            "scope": "OVERVIEW",
            "assessments": [
                {
                    "assessmentId": "PERFORMANCE:OVERALL",
                    "displayLabel": (
                        "Kết quả học tập yếu rõ trên nhiều chương; "
                        "kiến thức nền còn nhiều lỗ hổng"
                    ),
                    "dimension": "PERFORMANCE",
                    "status": "EVALUATED",
                    "label": "Kém",
                    "reasonCodes": [
                        "SEVERITY:CRITICAL",
                        "WEAKNESS_SCOPE:BROAD",
                        "WEAK_CHAPTER_COUNT:5",
                    ],
                    "limitations": [
                        "WEAKNESS_SCOPE:BROAD",
                        "WEAK_CHAPTERS:Chương 1 | Chương 3: Căn thức | Chương 4",
                        "WEAK_COGNITIVE:Thông hiểu | Vận dụng",
                        "COGNITIVE_ORDER_STRONG_TO_WEAK:Nhận biết | Vận dụng | Thông hiểu",
                        "COGNITIVE_STRONGEST:Nhận biết",
                        "COGNITIVE_WEAKEST:Thông hiểu",
                        "COGNITIVE_LABELS:Nhận biết:NEEDS_IMPROVEMENT | Vận dụng:NEEDS_IMPROVEMENT | Thông hiểu:NEEDS_IMPROVEMENT",
                    ],
                    "evidenceIds": ["E:PERFORMANCE:OVERALL"],
                },
                {
                    "assessmentId": "COGNITIVE:UNDERSTAND",
                    "displayLabel": "Thông hiểu",
                    "dimension": "COGNITIVE",
                    "status": "EVALUATED",
                    "label": "NEEDS_IMPROVEMENT",
                    "evidenceIds": ["E:COGNITIVE:UNDERSTAND"],
                },
                {
                    "assessmentId": "CHAPTER:cd.ch03",
                    "displayLabel": "Chương 3: Căn thức",
                    "dimension": "KNOWLEDGE",
                    "status": "EVALUATED",
                    "label": "NEEDS_IMPROVEMENT",
                    "evidenceIds": ["E:CHAPTER:cd.ch03"],
                },
                {
                    "assessmentId": "TREND:SUBJECT",
                    "displayLabel": "Điểm số gần đây có xu hướng giảm",
                    "dimension": "TREND",
                    "status": "EVALUATED",
                    "label": "DOWN",
                    "evidenceIds": ["E:TREND:SUBJECT"],
                },
            ],
            "constraints": {
                "allowedAssessmentRefs": [
                    "PERFORMANCE:OVERALL",
                    "COGNITIVE:UNDERSTAND",
                    "CHAPTER:cd.ch03",
                    "TREND:SUBJECT",
                ],
                "allowedEvidenceIds": [
                    "E:PERFORMANCE:OVERALL",
                    "E:COGNITIVE:UNDERSTAND",
                    "E:CHAPTER:cd.ch03",
                    "E:TREND:SUBJECT",
                ],
            },
        }
    )
    summary = _generator()._build_overview_situation_summary(request.assessments)
    assert summary is not None
    assert summary["severity"] == "CRITICAL"
    assert summary["weaknessScope"] == "BROAD"
    assert summary["weakChapterCount"] == 5
    assert "Chương 3: Căn thức" in summary["weakChapters"]
    assert summary["knowledgeFocus"] == ["Chương 3: Căn thức"]
    assert summary["cognitiveProfile"]["relativeStrongest"] == "Nhận biết"
    assert summary["cognitiveProfile"]["relativeWeakest"] == "Thông hiểu"
    assert summary["allCognitiveNeedImprovement"] is True
    # TREND DOWN without NOT_COMPARABLE stays in summary as comparable signal.
    assert summary["trend"]["direction"] == "DOWN"
    assert summary["trend"]["comparable"] is True
    assert "trendNote" not in summary
    user = _generator()._build_overview_user_content(request)
    assert '"weaknessScope": "BROAD"' in user
    assert "cognitiveProfile" in user
    assert "knowledgeFocus" in user
    assert '"items"' in user
    assert "usage" not in user or '"usage"' not in user


def test_overview_strips_can_chu_y_de_cai_thien_trend_tail():
    text = (
        "Kết quả học của em hiện tại đang ở mức kém, với nhiều lỗ hổng trong kiến thức nền. "
        "Em gặp khó khăn trong việc thông hiểu và vận dụng kiến thức, đặc biệt là ở các chương "
        "như Căn thức và Hệ thức lượng trong tam giác vuông. "
        "Điểm số gần đây của em có xu hướng giảm, điều này cần được chú ý để cải thiện trong thời gian tới."
    )
    out = _generator()._validate_and_sanitize(
        _raw(interpretation=text, evidence_ids=["E-1"]),
        _constraints(),
        scope=AIInsightScope.OVERVIEW,
    )
    interp = out[0].interpretation.casefold()
    assert "điều này cần được chú ý" not in interp
    assert "để cải thiện trong thời gian tới" not in interp
    assert "xu hướng giảm" in interp
    assert "CAUSAL_TREND_STRIPPED" in out[0].limitations


def test_overview_strips_causal_trend_tail_and_grounds_cognitive_evidence():
    assessments = [
        AIAssessmentRef.model_validate(
            {
                "assessmentId": "PERFORMANCE:OVERALL",
                "displayLabel": "Kết quả học tập yếu rõ trên nhiều chương",
                "dimension": "PERFORMANCE",
                "label": "Kém",
                "evidenceIds": ["E:PERFORMANCE:OVERALL"],
            }
        ),
        AIAssessmentRef.model_validate(
            {
                "assessmentId": "COGNITIVE:RECOGNIZE",
                "displayLabel": "Nhận biết",
                "dimension": "COGNITIVE",
                "label": "NEEDS_IMPROVEMENT",
                "evidenceIds": ["E:COGNITIVE:RECOGNIZE"],
            }
        ),
        AIAssessmentRef.model_validate(
            {
                "assessmentId": "COGNITIVE:UNDERSTAND",
                "displayLabel": "Thông hiểu",
                "dimension": "COGNITIVE",
                "label": "NEEDS_IMPROVEMENT",
                "evidenceIds": ["E:COGNITIVE:UNDERSTAND"],
            }
        ),
        AIAssessmentRef.model_validate(
            {
                "assessmentId": "COGNITIVE:APPLY",
                "displayLabel": "Vận dụng",
                "dimension": "COGNITIVE",
                "label": "NEEDS_IMPROVEMENT",
                "evidenceIds": ["E:COGNITIVE:APPLY"],
            }
        ),
        AIAssessmentRef.model_validate(
            {
                "assessmentId": "CHAPTER:cd.ch03",
                "displayLabel": "Chương 3: Căn thức",
                "dimension": "KNOWLEDGE",
                "label": "NEEDS_IMPROVEMENT",
                "evidenceIds": ["E:CHAPTER:cd.ch03"],
            }
        ),
        AIAssessmentRef.model_validate(
            {
                "assessmentId": "TREND:SUBJECT",
                "displayLabel": "Điểm số gần đây có xu hướng giảm",
                "dimension": "TREND",
                "label": "DOWN",
                "evidenceIds": ["E:TREND:SUBJECT"],
            }
        ),
    ]
    allowed = [f"E:{a.assessment_id}" for a in assessments]
    text = (
        "Em đang gặp khó khăn với kết quả học tập yếu rõ trên nhiều chương, "
        "đặc biệt ở Căn thức. Khả năng tư duy chủ yếu ở mức nhận biết, "
        "trong khi thông hiểu và vận dụng còn hạn chế. "
        "Gần đây điểm số có xu hướng giảm, điều này cho thấy em cần có sự quan tâm hơn nữa "
        "đến việc củng cố kiến thức nền."
    )
    out = _generator()._validate_and_sanitize(
        _raw(
            assessment_ref="PERFORMANCE:OVERALL",
            type="WEAKNESS|TREND",
            interpretation=text,
            evidence_ids=["E:PERFORMANCE:OVERALL"],
        ),
        _constraints(
            allowedAssessmentRefs=[a.assessment_id for a in assessments],
            allowedEvidenceIds=allowed,
            forbiddenClaims=["NOT_COMPARABLE_AS_ABILITY"],
        ),
        scope=AIInsightScope.OVERVIEW,
        assessments=assessments,
    )
    assert out[0].type == AIInsightType.WEAKNESS
    assert "điều này cho thấy" not in out[0].interpretation.casefold()
    assert "CAUSAL_TREND_STRIPPED" in out[0].limitations
    assert "E:COGNITIVE:RECOGNIZE" in out[0].evidence_ids
    assert "E:COGNITIVE:UNDERSTAND" in out[0].evidence_ids
    assert "E:COGNITIVE:APPLY" in out[0].evidence_ids
    assert "E:CHAPTER:cd.ch03" in out[0].evidence_ids


def test_overview_scrubs_thuc_tien_but_keeps_knowledge_tied_advice():
    text = "Em đang ở mức Khá. Em cần củng cố vận dụng để áp dụng kiến thức vào thực tiễn tốt hơn."
    out = _generator()._validate_and_sanitize(
        _raw(interpretation=text),
        _constraints(),
        scope=AIInsightScope.OVERVIEW,
    )
    assert out[0].type == AIInsightType.STRENGTH
    assert "thực tiễn" not in out[0].interpretation.casefold()
    assert "củng cố vận dụng" in out[0].interpretation.casefold()
    assert "Em đang ở mức Khá." in out[0].interpretation
    assert "INVENTED_CONTEXT_SCRUBBED" in out[0].limitations


def test_attitude_praise_from_attendance_is_rewritten():
    out = _generator()._validate_and_sanitize(
        _raw(
            interpretation=(
                "Em cần củng cố phương trình tích. "
                "Tuy nhiên, em có điểm chuyên cần đạt 100%, cho thấy em rất chăm chỉ tham gia lớp học."
            )
        ),
        _constraints(forbiddenClaims=["ATTITUDE_FROM_ATTENDANCE"]),
        scope=AIInsightScope.OVERVIEW,
    )
    assert out[0].type == AIInsightType.STRENGTH
    assert "chăm chỉ" not in out[0].interpretation.casefold()
    assert "đi học đầy đủ" in out[0].interpretation.casefold()


def test_llm_raw_accepts_missing_insight_id_and_camel_case():
    raw = LLMInsightsOutputRaw.model_validate(
        {
            "insights": [
                {
                    "type": "WEAKNESS",
                    "interpretation": "Em cần củng cố phần vận dụng.",
                    "assessmentRef": "A-1",
                    "evidenceIds": ["E-1"],
                }
            ]
        }
    )
    assert raw.insights[0].insight_id == "INS-1"
    assert raw.insights[0].assessment_ref == "A-1"
    assert raw.insights[0].evidence_ids == ["E-1"]


def test_as_ai_03_lazy_wording_rejected():
    out = _generator()._validate_and_sanitize(
        _raw(interpretation="Em còn lười luyện tập."), _constraints()
    )
    assert len(out) == 1
    assert out[0].type == AIInsightType.INSUFFICIENT
    assert "lười" not in out[0].interpretation
    assert out[0].evidence_ids == []
    assert out[0].recommendation is None


def test_as_ai_03_lazy_wording_in_explanation_rejected():
    out = _generator()._validate_and_sanitize(
        _raw(explanation="Do em lười biếng."), _constraints()
    )
    assert out[0].type == AIInsightType.INSUFFICIENT
    assert "biếng" not in (out[0].explanation or "")


def test_as_ai_04_ability_progress_rejected_when_forbidden():
    constraints = _constraints(forbiddenClaims=["NOT_COMPARABLE_AS_ABILITY"])
    for phrase in ("tiến bộ vượt bậc", "năng lực tiến bộ", "tiến bộ rõ rệt"):
        out = _generator()._validate_and_sanitize(
            _raw(interpretation=f"Em có {phrase} so với lần trước."), constraints
        )
        assert out[0].type == AIInsightType.INSUFFICIENT, phrase
        assert phrase not in out[0].interpretation


def test_ability_progress_allowed_when_not_forbidden():
    out = _generator()._validate_and_sanitize(
        _raw(interpretation="Em có tiến bộ rõ rệt ở bài này."), _constraints()
    )
    assert out[0].type == AIInsightType.STRENGTH


def test_non_insufficient_without_valid_evidence_converted():
    out = _generator()._validate_and_sanitize(
        _raw(evidence_ids=["E-FOREIGN"]), _constraints()
    )
    assert len(out) == 1
    assert out[0].type == AIInsightType.INSUFFICIENT
    assert out[0].evidence_ids == []


def test_insufficient_insight_without_evidence_is_kept_as_is():
    out = _generator()._validate_and_sanitize(
        _raw(type="INSUFFICIENT", evidence_ids=[], interpretation="Chưa đủ dữ liệu."),
        _constraints(),
    )
    assert out[0].type == AIInsightType.INSUFFICIENT
    assert out[0].interpretation == "Chưa đủ dữ liệu."


def test_build_messages_includes_guardrail_context():
    request = ScopedInsightRequest.model_validate(
        {
            "scope": "KNOWLEDGE",
            "targetRef": "NODE-42",
            "assessments": [
                {
                    "assessmentId": "KNOWLEDGE:NODE-42",
                    "displayLabel": "Bài 1",
                    "dimension": "KNOWLEDGE",
                    "reasonCodes": [
                        "PRIMARY_TARGET",
                        "TREE_ROLE:TARGET",
                        "TREE_LEVEL:KNOWLEDGE",
                    ],
                    "evidenceIds": ["E-1"],
                }
            ],
            "evidence": [
                {"evidenceId": "E-1", "type": "KNOWLEDGE_RESULT", "summary": "Bài 1"}
            ],
            "constraints": {
                "allowedAssessmentRefs": ["KNOWLEDGE:NODE-42"],
                "allowedEvidenceIds": ["E-1"],
                "allowedRecommendationTargets": ["Phân số"],
                "forbiddenClaims": ["NOT_COMPARABLE_AS_ABILITY"],
            },
        }
    )
    messages = _generator()._build_messages(request)
    user_content = messages[1]["content"]
    assert '"tree"' in user_content
    assert '"allowedEvidenceIds"' in user_content
    assert "E-1" in user_content
    assert "Phân số" in user_content
    assert "NODE-42" in user_content
    assert "forbiddenClaims" not in user_content
    assert "NOT_COMPARABLE_AS_ABILITY" not in user_content


def test_as_ai_06_empty_assessments_returns_insufficient_without_calling_openai():
    client = MagicMock()
    generator = StudentInsightGenerator(openai_client=client)
    request = ScopedInsightRequest(scope=AIInsightScope.OVERVIEW, assessments=[])

    response = asyncio.run(generator.generate(request))

    assert response.status == AIInsightStatus.INSUFFICIENT_DATA
    assert len(response.insights) == 1
    assert response.insights[0].type == AIInsightType.INSUFFICIENT
    assert response.fallback_reason == "NO_ASSESSMENTS_PROVIDED"
    client.chat.completions.create.assert_not_called()


def test_generate_overview_with_all_insights_dropped_uses_safe_fallback():
    client = MagicMock()
    generator = StudentInsightGenerator(openai_client=client)
    request = ScopedInsightRequest(
        scope=AIInsightScope.OVERVIEW,
        assessments=[
            AIAssessmentRef(
                assessmentId="PERFORMANCE:OVERALL",
                displayLabel="Kết quả học tập còn yếu",
                dimension="PERFORMANCE",
                label="Kém",
                evidenceIds=["E:PERFORMANCE:OVERALL"],
            )
        ],
        constraints=_constraints(
            allowedAssessmentRefs=["PERFORMANCE:OVERALL"],
            allowedEvidenceIds=["E:PERFORMANCE:OVERALL"],
        ),
    )

    async def fake_call(_messages, **_kwargs):
        # Passes overview validate_insight gate but is dropped by sanitize (foreign ref).
        text = (
            "Kết quả học tập hiện còn yếu trên nhiều nội dung đã được đánh giá trong hồ sơ. "
            "Em còn gặp khó khăn khi xử lý các dạng bài quen thuộc cũng như khi cần giải thích "
            "bản chất kiến thức và vận dụng vào bài tập. Hồ sơ chưa ghi nhận điểm mạnh nổi bật "
            "để cân bằng bức tranh tổng quan của em trong giai đoạn gần đây. "
            "Các nhận định trên chỉ dựa trên dữ liệu Backend đã cung cấp và không suy thêm nguyên nhân."
        )
        return _raw(
            assessment_ref="A-999",
            type="WEAKNESS",
            interpretation=text,
            explanation="Nhận xét dựa trên kết quả tổng thể và các assessment trong hồ sơ.",
            recommendation={
                "targetRef": "",
                "text": "Củng cố các nội dung còn hạn chế đã nêu.",
            },
            evidence_ids=["E:PERFORMANCE:OVERALL"],
        )

    generator._call_llm = fake_call  # type: ignore[method-assign]
    response = asyncio.run(generator.generate(request))

    assert response.status == AIInsightStatus.SAFE_FALLBACK
    assert response.fallback_reason == "NO_VALID_INSIGHTS"
    assert len(response.insights) == 1
    assert response.insights[0].interpretation.strip()
    assert "SAFE_FALLBACK" in response.insights[0].limitations


def test_generate_llm_exception_on_overview_uses_safe_fallback():
    client = MagicMock()
    generator = StudentInsightGenerator(openai_client=client, model="gpt-4o-mini")
    request = ScopedInsightRequest(
        scope=AIInsightScope.OVERVIEW,
        assessments=[
            AIAssessmentRef(
                assessmentId="PERFORMANCE:OVERALL",
                displayLabel="Kết quả học tập còn yếu",
                dimension="PERFORMANCE",
                label="Kém",
                evidenceIds=["E:PERFORMANCE:OVERALL"],
            )
        ],
        constraints=_constraints(
            allowedAssessmentRefs=["PERFORMANCE:OVERALL"],
            allowedEvidenceIds=["E:PERFORMANCE:OVERALL"],
        ),
        generationConfigVersion="2.5",
    )

    async def boom(_messages, **_kwargs):
        raise RuntimeError("upstream timeout")

    generator._call_llm = boom  # type: ignore[method-assign]
    response = asyncio.run(generator.generate(request))

    assert response.status == AIInsightStatus.SAFE_FALLBACK
    assert "timeout" in (response.fallback_reason or "").casefold()
    assert "gpt-4o-mini" in response.generation_config_version


def test_overview_strips_generic_advice_phrases():
    text = "Em học ổn. Hãy cố gắng cải thiện tốc độ làm bài."
    out = _generator()._validate_and_sanitize(
        _raw(interpretation=text),
        _constraints(),
        scope=AIInsightScope.OVERVIEW,
    )
    assert out[0].type == AIInsightType.STRENGTH
    assert "cố gắng" not in out[0].interpretation.casefold()
    assert out[0].interpretation.startswith("Em học ổn")
    assert "GENERIC_ADVICE_STRIPPED" in out[0].limitations
    assert out[0].interpretation != "Chưa đủ dữ liệu để đưa ra nhận xét."


def test_overview_allows_missing_question_evidence():
    out = _generator()._validate_and_sanitize(
        _raw(
            evidence_ids=[], interpretation="Em đạt kết quả tốt ở chương bất đẳng thức."
        ),
        _constraints(),
        scope=AIInsightScope.OVERVIEW,
    )
    assert out[0].type == AIInsightType.STRENGTH
    assert out[0].explanation is None
    assert out[0].recommendation is None
    assert out[0].evidence_ids  # filled from allowed evidence whitelist


def test_overview_collapse_keeps_single_paragraph():
    from app.schemas.student_insight import AIInsightItem

    items = [
        AIInsightItem(
            insightId="1",
            assessmentRef="A-1",
            type=AIInsightType.STRENGTH,
            interpretation="Đoạn một.",
            evidenceIds=["E-1"],
        ),
        AIInsightItem(
            insightId="2",
            assessmentRef="A-1",
            type=AIInsightType.TREND,
            interpretation="Đoạn hai.",
            evidenceIds=["E-2"],
        ),
    ]
    collapsed = StudentInsightGenerator._collapse_overview_to_single_paragraph(items)
    assert len(collapsed) == 1
    assert collapsed[0].interpretation == "Đoạn một."
    assert collapsed[0].explanation is None
    assert collapsed[0].recommendation is None


def test_scoped_knowledge_user_content_is_json_pack():
    request = ScopedInsightRequest.model_validate(
        {
            "scope": "KNOWLEDGE",
            "targetRef": "cd.ch01.b01",
            "generationConfigVersion": "3.5",
            # Mimic AiWireAliasMapper output: A1/E1 ids + TREE_NODE_REF for nesting.
            "assessments": [
                {
                    "assessmentId": "A1",
                    "displayLabel": "Chương 1",
                    "dimension": "KNOWLEDGE",
                    "status": "EVALUATED",
                    "label": "NEEDS_IMPROVEMENT",
                    "reasonCodes": [
                        "TREE_ROLE:PARENT",
                        "VS_TARGET:PARENT",
                        "TREE_LEVEL:CHAPTER",
                        "TREE_NODE_REF:cd.ch01",
                        "ENOUGH_DATA:false",
                    ],
                    "limitations": ["SINGLE_ASSIGNMENT", "LIMITED_EVIDENCE"],
                    "evidenceIds": ["E1"],
                },
                {
                    "assessmentId": "A2",
                    "displayLabel": "Bài 1",
                    "dimension": "KNOWLEDGE",
                    "status": "EVALUATED",
                    "label": "NEEDS_IMPROVEMENT",
                    "reasonCodes": [
                        "PRIMARY_TARGET",
                        "TREE_ROLE:TARGET",
                        "TREE_LEVEL:LESSON",
                        "TREE_NODE_REF:cd.ch01.b01",
                        "ENOUGH_DATA:false",
                    ],
                    "limitations": ["SINGLE_ASSIGNMENT", "LIMITED_EVIDENCE"],
                    "evidenceIds": ["E2"],
                },
                {
                    "assessmentId": "A3",
                    "displayLabel": "Giải được phương trình dạng ax + b = 0",
                    "dimension": "KNOWLEDGE",
                    "status": "EVALUATED",
                    "label": "NEEDS_IMPROVEMENT",
                    "reasonCodes": [
                        "TREE_ROLE:CHILD",
                        "VS_TARGET:SAME",
                        "TREE_LEVEL:KNOWLEDGE",
                        "TREE_NODE_REF:cd.ch01.b01.k01",
                        "ENOUGH_DATA:false",
                    ],
                    "limitations": ["SINGLE_ASSIGNMENT", "LIMITED_EVIDENCE"],
                    "evidenceIds": ["E3"],
                },
            ],
            "evidence": [
                {
                    "evidenceId": "E2",
                    "type": "KNOWLEDGE",
                    "summary": "Bài 1",
                    "achievementRate": 0.3,
                    "questionCount": 3,
                },
                {
                    "evidenceId": "E3",
                    "type": "KNOWLEDGE",
                    "summary": "Giải được phương trình dạng ax + b = 0",
                },
            ],
            "constraints": {
                "allowedAssessmentRefs": ["A1", "A2", "A3"],
                "allowedEvidenceIds": ["E2", "E3"],
                "allowedRecommendationTargets": [
                    "Giải được phương trình dạng ax + b = 0"
                ],
                "forbiddenClaims": ["NOT_COMPARABLE_AS_ABILITY"],
            },
        }
    )
    user = _generator()._build_knowledge_user_content(request)
    assert '"tree"' in user
    assert '"parent"' in user
    assert '"isTarget": true' in user or '"isTarget":true' in user
    assert '"nodeRef": "cd.ch01"' in user or '"nodeRef":"cd.ch01"' in user
    assert "cd.ch01.b01.k01" in user
    assert "LIMITED_EVIDENCE" in user
    assert "achievementRate" not in user
    assert "0.3" not in user
    assert "Giải được phương trình dạng ax + b = 0" in user
    assert '"children"' in user
    assert "11111111" not in user


def test_overview_situation_summary_works_with_aliased_performance_id():
    assessments = [
        AIAssessmentRef.model_validate(
            {
                "assessmentId": "A6",
                "displayLabel": "Kết quả học tập khá; còn một số nội dung cần siết thêm",
                "dimension": "PERFORMANCE",
                "label": "Khá",
                "reasonCodes": [
                    "SEVERITY:MODERATE",
                    "WEAKNESS_SCOPE:FOCUSED",
                    "WEAK_CHAPTER_COUNT:0",
                ],
                "limitations": [
                    "COGNITIVE_STRONGEST:Thông hiểu",
                    "COGNITIVE_WEAKEST:Vận dụng",
                    "COGNITIVE_ORDER_STRONG_TO_WEAK:Thông hiểu | Nhận biết | Vận dụng",
                ],
                "evidenceIds": ["E6"],
            }
        ),
        AIAssessmentRef.model_validate(
            {
                "assessmentId": "A2",
                "displayLabel": "Vận dụng",
                "dimension": "COGNITIVE",
                "label": "NEEDS_IMPROVEMENT",
                "evidenceIds": ["E2"],
            }
        ),
    ]
    summary = StudentInsightGenerator._build_overview_situation_summary(assessments)
    assert summary is not None
    assert summary["performanceLabel"] == "Khá"
    assert summary["severity"] == "MODERATE"
    assert summary["cognitiveProfile"]["relativeStrongest"] == "Thông hiểu"
    assert summary["cognitiveProfile"]["relativeWeakest"] == "Vận dụng"


def test_overview_strips_theo_doi_them_trend_tail():
    text = (
        "Kết quả học của em ở mức khá. "
        "Gần đây điểm số của em có xu hướng giảm, điều này cần được theo dõi thêm."
    )
    out = _generator()._validate_and_sanitize(
        _raw(interpretation=text, evidence_ids=["E-1"]),
        _constraints(),
        scope=AIInsightScope.OVERVIEW,
    )
    interp = out[0].interpretation.casefold()
    assert "theo dõi thêm" not in interp
    assert "xu hướng giảm" in interp
    assert "CAUSAL_TREND_STRIPPED" in out[0].limitations


def test_overview_system_prompt_omits_cognitive_fewshots():
    request = ScopedInsightRequest.model_validate(
        {
            "scope": "OVERVIEW",
            "assessments": [
                {
                    "assessmentId": "A1",
                    "displayLabel": "Kết quả học tập còn yếu",
                    "dimension": "PERFORMANCE",
                    "label": "Kém",
                    "evidenceIds": ["E1"],
                }
            ],
            "evidence": [
                {
                    "evidenceId": "E1",
                    "type": "PERFORMANCE_RESULT",
                    "summary": "Kết quả tổng thể",
                }
            ],
            "constraints": {
                "allowedAssessmentRefs": ["A1"],
                "allowedEvidenceIds": ["E1"],
                "allowedRecommendationTargets": [],
                "forbiddenClaims": [],
            },
        }
    )
    system = _generator()._build_messages(request)[0]["content"]
    assert system.startswith("# VAI TRÒ")
    assert "Lỗi đã xác nhận" in system
    assert "80–120 từ" in system
    assert "KHÔNG nhắc tên môn học" in system
    assert "VERIFIED_CODE" in system
    assert "QUY TẮC SỬ DỤNG VÍ DỤ" not in system
    assert "Mẫu C3" not in system


def test_knowledge_system_prompt_matches_compact_style():
    request = ScopedInsightRequest.model_validate(
        {
            "scope": "KNOWLEDGE",
            "assessments": [
                {
                    "assessmentId": "K1",
                    "displayLabel": "Phương trình bậc nhất",
                    "dimension": "KNOWLEDGE",
                    "label": "Cần cải thiện",
                    "evidenceIds": ["E1"],
                }
            ],
            "evidence": [
                {
                    "evidenceId": "E1",
                    "type": "KNOWLEDGE_RESULT",
                    "summary": "Kết quả node kiến thức",
                }
            ],
            "constraints": {
                "allowedAssessmentRefs": ["K1"],
                "allowedEvidenceIds": ["E1"],
                "allowedRecommendationTargets": [],
                "forbiddenClaims": [],
            },
        }
    )
    system = _generator()._build_messages(request)[0]["content"]
    assert system.startswith("# VAI TRÒ")
    assert "isTarget" in system
    assert "vsTarget" in system
    assert "focus=STRENGTH" in system
    assert "THANG NGÔN NGỮ THEO NHÃN" in system
    assert "80–120 từ" in system
    assert "NGUYÊN TẮC TRIỂN KHAI VÍ DỤ" in system
    assert "KHÔNG phải mẫu câu cố định" in system
    assert "STRENGTH – Điểm mạnh" in system
    assert "WEAKNESS – Điểm cần cải thiện" in system
    assert "MIXED – Kết quả chưa đồng đều" in system
    assert "QUY TẮC DIỄN GIẢI YÊU CẦU CẦN ĐẠT" in system
    assert "Không tự thêm" in system
    assert "TỰ KIỂM" not in system
    assert "QUY TẮC SỬ DỤNG VÍ DỤ" not in system


def test_knowledge_pack_strength_focus_omits_global_errors():
    request = ScopedInsightRequest.model_validate(
        {
            "scope": "KNOWLEDGE",
            "targetRef": "cd.ch01.b02",
            "assessments": [
                {
                    "assessmentId": "A1",
                    "displayLabel": "Bài 2",
                    "dimension": "KNOWLEDGE",
                    "status": "EVALUATED",
                    "label": "GOOD",
                    "reasonCodes": [
                        "PRIMARY_TARGET",
                        "TREE_ROLE:TARGET",
                        "TREE_LEVEL:LESSON",
                        "TREE_NODE_REF:cd.ch01.b02",
                        "ENOUGH_DATA:true",
                    ],
                    "evidenceIds": ["E1"],
                },
                {
                    "assessmentId": "A2",
                    "displayLabel": "Phát hiện 3 lỗi đã xác nhận",
                    "dimension": "ERROR",
                    "status": "EVALUATED",
                    "label": "EVALUATED",
                    "evidenceIds": ["E2"],
                },
            ],
            "evidence": [
                {"evidenceId": "E1", "type": "KNOWLEDGE", "summary": "Bài 2"},
                {
                    "evidenceId": "E2",
                    "type": "ERROR",
                    "summary": "Phát hiện 3 lỗi đã xác nhận",
                },
            ],
            "constraints": {
                "allowedAssessmentRefs": ["A1", "A2"],
                "allowedEvidenceIds": ["E1", "E2"],
                "allowedRecommendationTargets": [],
                "forbiddenClaims": [],
            },
        }
    )
    user = _generator()._build_knowledge_user_content(request)
    assert '"focus": "STRENGTH"' in user or '"focus":"STRENGTH"' in user
    assert (
        'confirmedErrors": []' in user.replace(" ", "")
        or '"confirmedErrors": []' in user
    )
    assert "Phát hiện 3 lỗi" not in user
    assert "type phải là STRENGTH" in user


def test_knowledge_validate_scrubs_digits_and_nulls_recommendation():
    from app.schemas.student_insight import LLMInsightsOutputRaw

    request = ScopedInsightRequest.model_validate(
        {
            "scope": "KNOWLEDGE",
            "assessments": [
                {
                    "assessmentId": "LESSON:cd.ch01.b01",
                    "displayLabel": "Bài 1",
                    "dimension": "KNOWLEDGE",
                    "label": "NEEDS_IMPROVEMENT",
                    "limitations": ["SINGLE_ASSIGNMENT"],
                    "evidenceIds": ["E1"],
                }
            ],
            "evidence": [
                {"evidenceId": "E1", "type": "KNOWLEDGE_RESULT", "summary": "Bài 1"}
            ],
            "constraints": {
                "allowedAssessmentRefs": ["LESSON:cd.ch01.b01"],
                "allowedEvidenceIds": ["E1"],
                "allowedRecommendationTargets": ["Bài 1"],
                "forbiddenClaims": [],
            },
        }
    )
    raw = LLMInsightsOutputRaw.model_validate(
        {
            "insights": [
                {
                    "insightId": "INS-1",
                    "type": "WEAKNESS",
                    "interpretation": (
                        "Ở Bài 1, em còn gặp khó khăn với toán ở mức 45%. "
                        "Kết quả ghi nhận cho thấy cần theo dõi thêm."
                    ),
                    "explanation": "không dùng",
                    "recommendation": {"targetRef": "Bài 1", "text": "Ôn lại Bài 1"},
                    "evidenceIds": ["E1", "E_FAKE"],
                    "limitations": ["SINGLE_ASSIGNMENT", "MADE_UP"],
                }
            ]
        }
    )
    items = _generator()._validate_and_sanitize(
        raw, request.constraints, scope=request.scope, assessments=request.assessments
    )
    assert len(items) == 1
    assert items[0].recommendation is None
    assert items[0].explanation is None
    assert items[0].evidence_ids == ["E1"]
    assert "45" not in items[0].interpretation
    assert "%" not in items[0].interpretation
    assert "toán" not in items[0].interpretation.lower()
    assert "SINGLE_ASSIGNMENT" in items[0].limitations
    assert "MADE_UP" not in items[0].limitations


def test_knowledge_validate_strips_caution_filler_when_enough_data():
    from app.schemas.student_insight import LLMInsightsOutputRaw

    request = ScopedInsightRequest.model_validate(
        {
            "scope": "KNOWLEDGE",
            "assessments": [
                {
                    "assessmentId": "A1",
                    "displayLabel": "Chương căn thức",
                    "dimension": "KNOWLEDGE",
                    "label": "GOOD",
                    "reasonCodes": [
                        "PRIMARY_TARGET",
                        "TREE_ROLE:TARGET",
                        "ENOUGH_DATA:true",
                    ],
                    "limitations": [],
                    "evidenceIds": ["E1"],
                }
            ],
            "evidence": [
                {"evidenceId": "E1", "type": "KNOWLEDGE", "summary": "Chương căn thức"}
            ],
            "constraints": {
                "allowedAssessmentRefs": ["A1"],
                "allowedEvidenceIds": ["E1"],
                "allowedRecommendationTargets": [],
                "forbiddenClaims": [],
            },
        }
    )
    raw = LLMInsightsOutputRaw.model_validate(
        {
            "insights": [
                {
                    "insightId": "INS-1",
                    "type": "STRENGTH",
                    "interpretation": (
                        "Ở chương này, em thực hiện tốt trong phạm vi được đánh giá, "
                        "đặc biệt với việc nhận biết khái niệm về căn bậc hai. "
                        "Kết quả này ghi nhận qua bài đánh giá gần đây."
                    ),
                    "evidenceIds": ["E1"],
                    "limitations": [],
                }
            ]
        }
    )
    items = _generator()._validate_and_sanitize(
        raw, request.constraints, scope=request.scope, assessments=request.assessments
    )
    assert "bài đánh giá gần đây" not in items[0].interpretation.casefold()
    assert "thực hiện tốt" in items[0].interpretation.casefold()
