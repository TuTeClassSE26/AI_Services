"""Schemas for the scoped AI insight pipeline (v2)."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class AIInsightScope(str, Enum):
    OVERVIEW = "OVERVIEW"
    KNOWLEDGE = "KNOWLEDGE"
    COGNITIVE = "COGNITIVE"
    ASSIGNMENT = "ASSIGNMENT"
    ERROR_PATTERN = "ERROR_PATTERN"


class AIInsightStatus(str, Enum):
    NOT_GENERATED = "NOT_GENERATED"
    GENERATING = "GENERATING"
    READY = "READY"
    STALE = "STALE"
    FAILED = "FAILED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    SAFE_FALLBACK = "SAFE_FALLBACK"
    # Legacy alias kept for older clients / cached payloads.
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class AIInsightType(str, Enum):
    STRENGTH = "STRENGTH"
    WEAKNESS = "WEAKNESS"
    IMPROVEMENT = "IMPROVEMENT"  # doc alias for WEAKNESS
    TREND = "TREND"
    RECOMMENDATION = "RECOMMENDATION"
    INSUFFICIENT = "INSUFFICIENT"


class AIInsightContext(BaseModel):
    model_config = {"populate_by_name": True}

    scope: str
    target_ref: str | None = Field(default=None, alias="targetRef")
    class_id: str = Field(alias="classId")
    student_id: str = Field(alias="studentId")
    subject_id: str = Field(alias="subjectId")
    subject_name: str | None = Field(default=None, alias="subjectName")
    from_utc: datetime | None = Field(default=None, alias="fromUtc")
    to_utc_exclusive: datetime | None = Field(default=None, alias="toUtcExclusive")
    locale: str = "vi-VN"
    policy_version: str = Field(default="1.0", alias="policyVersion")


class AIEvidenceItem(BaseModel):
    model_config = {"populate_by_name": True}

    evidence_id: str = Field(alias="evidenceId")
    type: str = Field(alias="type")
    summary: str = Field(alias="summary")
    earned_score: float | None = Field(default=None, alias="earnedScore")
    possible_score: float | None = Field(default=None, alias="possibleScore")
    achievement_rate: float | None = Field(default=None, alias="achievementRate")
    question_count: int | None = Field(default=None, alias="questionCount")
    assignment_count: int | None = Field(default=None, alias="assignmentCount")
    source_refs: list[str] = Field(default_factory=list, alias="sourceRefs")


class AIAssessmentRef(BaseModel):
    model_config = {"populate_by_name": True}

    assessment_id: str = Field(alias="assessmentId")
    display_label: str = Field(alias="displayLabel")
    achievement_rate: float | None = Field(default=None, alias="achievementRate")
    status_label: str | None = Field(default=None, alias="statusLabel")
    dimension: str | None = None
    status: str | None = None
    label: str | None = None
    reason_codes: list[str] = Field(default_factory=list, alias="reasonCodes")
    limitations: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list, alias="evidenceIds")


class AIInsightConstraints(BaseModel):
    model_config = {"populate_by_name": True}

    allowed_assessment_refs: list[str] = Field(default_factory=list, alias="allowedAssessmentRefs")
    allowed_recommendation_targets: list[str] = Field(
        default_factory=list, alias="allowedRecommendationTargets"
    )
    allowed_evidence_ids: list[str] = Field(default_factory=list, alias="allowedEvidenceIds")
    forbidden_claims: list[str] = Field(default_factory=list, alias="forbiddenClaims")


class ScopedInsightRequest(BaseModel):
    model_config = {"populate_by_name": True}

    scope: AIInsightScope
    target_ref: str | None = Field(default=None, alias="targetRef")
    schema_version: str = Field(default="2.4", alias="schemaVersion")
    policy_version: str = Field(default="1.0", alias="policyVersion")
    generation_config_version: str = Field(default="2.4", alias="generationConfigVersion")
    context: AIInsightContext | None = None
    assessments: list[AIAssessmentRef] = Field(default_factory=list)
    evidence: list[AIEvidenceItem] = Field(default_factory=list)
    constraints: AIInsightConstraints = Field(default_factory=AIInsightConstraints)
    student_pronoun: str = Field(default="em", alias="studentPronoun")


class AIInsightRecommendation(BaseModel):
    model_config = {"populate_by_name": True}

    target_ref: str = Field(alias="targetRef")
    text: str


class AIInsightItem(BaseModel):
    model_config = {"populate_by_name": True}

    insight_id: str = Field(alias="insightId")
    assessment_ref: str | None = Field(default=None, alias="assessmentRef")
    type: AIInsightType
    interpretation: str
    explanation: str | None = None
    evidence_ids: list[str] = Field(default_factory=list, alias="evidenceIds")
    recommendation: AIInsightRecommendation | None = None
    limitations: list[str] = Field(default_factory=list)


class StructuredAIInsightsResponse(BaseModel):
    model_config = {"populate_by_name": True}

    scope: AIInsightScope
    target_ref: str | None = Field(default=None, alias="targetRef")
    status: AIInsightStatus
    input_hash: str = Field(default="", alias="inputHash")
    generated_at: datetime | None = Field(default=None, alias="generatedAt")
    schema_version: str = Field(default="2.4", alias="schemaVersion")
    policy_version: str = Field(default="1.0", alias="policyVersion")
    generation_config_version: str = Field(default="2.4", alias="generationConfigVersion")
    insights: list[AIInsightItem] = Field(default_factory=list)
    fallback_reason: str | None = Field(default=None, alias="fallbackReason")


class LLMInsightItemRaw(BaseModel):
    """Tolerant LLM output shape — models often omit ids or use camelCase."""

    model_config = {"populate_by_name": True, "extra": "ignore"}

    insight_id: str = Field(default="INS-1", alias="insightId")
    assessment_ref: str | None = Field(default=None, alias="assessmentRef")
    type: str
    interpretation: str
    explanation: str | None = None
    evidence_ids: list[str] = Field(default_factory=list, alias="evidenceIds")
    recommendation: AIInsightRecommendation | str | None = None
    limitations: list[str] = Field(default_factory=list)

    @field_validator("insight_id", mode="before")
    @classmethod
    def _default_insight_id(cls, value: Any) -> str:
        if isinstance(value, str) and value.strip():
            return value.strip()
        return "INS-1"

    @field_validator("recommendation", mode="before")
    @classmethod
    def _coerce_recommendation(cls, value: Any) -> Any:
        if value is None or isinstance(value, (str, dict, AIInsightRecommendation)):
            return value
        return None

    def normalized_recommendation(self) -> AIInsightRecommendation | None:
        if self.recommendation is None:
            return None
        if isinstance(self.recommendation, AIInsightRecommendation):
            return self.recommendation
        if isinstance(self.recommendation, dict):
            return AIInsightRecommendation.model_validate(self.recommendation)
        text = str(self.recommendation).strip()
        if not text:
            return None
        return AIInsightRecommendation(targetRef="", text=text)


class LLMInsightsOutputRaw(BaseModel):
    model_config = {"populate_by_name": True, "extra": "ignore"}

    insights: list[LLMInsightItemRaw] = Field(default_factory=list)
