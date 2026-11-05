"""Scoped AI insight generator (v2)."""
from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionMessageParam

from app.schemas.student_insight import (
    AIInsightConstraints,
    AIInsightItem,
    AIInsightScope,
    AIInsightStatus,
    AIInsightType,
    LLMInsightsOutputRaw,
    ScopedInsightRequest,
    StructuredAIInsightsResponse,
)

logger = logging.getLogger(__name__)

_SYSTEM_BASE = """Bạn là trợ lý sư phạm hỗ trợ giáo viên đánh giá học sinh tiểu học và THCS.
Quy tắc bắt buộc:
- Chỉ dùng các assessmentRef và evidenceId được cung cấp trong allowedAssessmentRefs và allowedEvidenceIds.
- Không suy đoán nguyên nhân cảm xúc hoặc tâm lý học sinh.
- Không dùng các từ ngữ trong forbiddenClaims.
- Dùng đại từ "{pronoun}" để chỉ học sinh.
- Trả về đúng schema JSON được yêu cầu.
- Nếu không đủ bằng chứng, trả insight type=INSUFFICIENT."""

_SCOPE_PROMPTS: dict[AIInsightScope, str] = {
    AIInsightScope.OVERVIEW: """
Nhiệm vụ: Nhận xét tổng quan kết quả học tập.
- Nêu 1-2 điểm nổi bật từ assessments được cung cấp.
- Không liệt kê toàn bộ số liệu.""",
    AIInsightScope.KNOWLEDGE: """
Nhiệm vụ: Nhận xét về kiến thức/chủ đề cụ thể trong targetRef.
- Chỉ nhận định về node được chỉ định.""",
    AIInsightScope.COGNITIVE: """
Nhiệm vụ: Nhận xét về mức tư duy (Nhận biết/Thông hiểu/Vận dụng).""",
    AIInsightScope.ASSIGNMENT: """
Nhiệm vụ: Nhận xét về một bài cụ thể.""",
    AIInsightScope.ERROR_PATTERN: """
Nhiệm vụ: Mô tả lỗi tự luận đã ghi nhận.""",
}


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
            validated_insights = self._validate_and_sanitize(raw_output, request.constraints)
            return self._build_response(request, validated_insights, status=AIInsightStatus.READY)
        except Exception as exc:
            logger.warning("StudentInsightGenerator failed: %s", exc)
            return self._failed_response(request, str(exc))

    def _build_messages(self, request: ScopedInsightRequest) -> list[ChatCompletionMessageParam]:
        scope_prompt = _SCOPE_PROMPTS.get(request.scope, "")
        system_content = f"{_SYSTEM_BASE.format(pronoun=request.student_pronoun)}\n\n{scope_prompt}"

        assessments_text = "\n".join(
            f"- {a.assessment_id}: {a.display_label}"
            + (f" ({a.achievement_rate:.0%})" if a.achievement_rate is not None else "")
            + (f" [{a.status_label}]" if a.status_label else "")
            for a in request.assessments
        )

        evidence_text = "\n".join(
            f"- {e.evidence_id}: {e.summary}"
            for e in request.evidence[:20]
        ) if request.evidence else "Không có bằng chứng chi tiết."

        forbidden_text = ", ".join(request.constraints.forbidden_claims) or "Không có"

        user_content = f"""
Dữ liệu đánh giá (scope={request.scope.value}):

ASSESSMENTS:
{assessments_text}

BẰNG CHỨNG:
{evidence_text}

RÀNG BUỘC:
- forbiddenClaims: {forbidden_text}
- Trả về JSON với field "insights" (mảng các insight).
"""
        return [
            {"role": "system", "content": system_content},
            {"role": "user", "content": user_content},
        ]

    async def _call_llm(self, messages: list[ChatCompletionMessageParam]) -> LLMInsightsOutputRaw:
        response = await self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            response_format={"type": "json_object"},
            temperature=0.3,
            max_tokens=1500,
        )
        content = response.choices[0].message.content or "{}"
        raw_data = json.loads(content)
        return LLMInsightsOutputRaw.model_validate(raw_data)

    def _validate_and_sanitize(
        self,
        raw: LLMInsightsOutputRaw,
        constraints: AIInsightConstraints,
    ) -> list[AIInsightItem]:
        validated: list[AIInsightItem] = []
        allowed_refs = set(constraints.allowed_assessment_refs)
        allowed_evidence = set(constraints.allowed_evidence_ids)

        for item in raw.insights:
            if item.assessment_ref and allowed_refs and item.assessment_ref not in allowed_refs:
                continue

            filtered_evidence = [
                eid for eid in item.evidence_ids if not allowed_evidence or eid in allowed_evidence
            ]

            try:
                insight_type = AIInsightType(item.type)
            except ValueError:
                insight_type = AIInsightType.INSUFFICIENT

            validated.append(AIInsightItem(
                insight_id=item.insight_id,
                assessment_ref=item.assessment_ref,
                type=insight_type,
                interpretation=item.interpretation,
                explanation=item.explanation,
                evidence_ids=filtered_evidence,
                recommendation=item.recommendation,
            ))

        return validated

    def _build_response(
        self,
        request: ScopedInsightRequest,
        insights: list[AIInsightItem],
        status: AIInsightStatus,
    ) -> StructuredAIInsightsResponse:
        return StructuredAIInsightsResponse(
            scope=request.scope,
            target_ref=request.target_ref,
            status=status,
            input_hash="",
            generated_at=datetime.now(UTC),
            schema_version=request.schema_version,
            policy_version=request.policy_version,
            generation_config_version=request.generation_config_version,
            insights=insights,
            fallback_reason=None,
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
        )
        return StructuredAIInsightsResponse(
            scope=request.scope,
            target_ref=request.target_ref,
            status=AIInsightStatus.INSUFFICIENT_EVIDENCE,
            input_hash="",
            generated_at=datetime.now(UTC),
            schema_version=request.schema_version,
            policy_version=request.policy_version,
            generation_config_version=request.generation_config_version,
            insights=[fallback_insight],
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
            generation_config_version=request.generation_config_version,
            insights=[],
            fallback_reason=reason,
        )
