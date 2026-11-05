"""Schemas for the scoped AI insight pipeline (v2)."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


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
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class AIInsightType(str, Enum):
    STRENGTH = "STRENGTH"
    WEAKNESS = "WEAKNESS"
    TREND = "TREND"
    RECOMMENDATION = "RECOMMENDATION"
    INSUFFICIENT = "INSUFFICIENT"


class AIEvidenceItem(BaseModel):
    model_config = {"populate_by_name": True}

    evidence_id: str = Field(alias="evidenceId")
    type: str = Field(alias="type")
    summary: str = Field(alias="summary")


class AIAssessmentRef(BaseModel):
    model_config = {"populate_by_name": True}

    assessment_id: str = Field(alias="assessmentId")
    display_label: str = Field(alias="displayLabel")
    achievement_rate: float | None = Field(default=None, alias="achievementRate")
    status_label: str | None = Field(default=None, alias="statusLabel")


class AIInsightConstraints(BaseModel):
    model_config = {"populate_by_name": True}

    allowed_assessment_refs: list[str] = Field(default_factory=list, alias="allowedAssessmentRefs")
    allowed_recommendation_targets: list[str] = Field(default_factory=list, alias="allowedRecommendationTargets")
    allowed_evidence_ids: list[str] = Field(default_factory=list, alias="allowedEvidenceIds")
    forbidden_claims: list[str] = Field(default_factory=list, alias="forbiddenClaims")


class ScopedInsightRequest(BaseModel):
    model_config = {"populate_by_name": True}

    scope: AIInsightScope
    target_ref: str | None = Field(default=None, alias="targetRef")
    schema_version: str = Field(default="1.0", alias="schemaVersion")
    policy_version: str = Field(default="1.0", alias="policyVersion")
    generation_config_version: str = Field(default="1.0", alias="generationConfigVersion")
    assessments: list[AIAssessmentRef] = Field(default_factory=list)
    evidence: list[AIEvidenceItem] = Field(default_factory=list)
    constraints: AIInsightConstraints = Field(default_factory=AIInsightConstraints)
    student_pronoun: str = Field(default="em", alias="studentPronoun")


class AIInsightItem(BaseModel):
    model_config = {"populate_by_name": True}

    insight_id: str = Field(alias="insightId")
    assessment_ref: str | None = Field(default=None, alias="assessmentRef")
    type: AIInsightType
    interpretation: str
    explanation: str | None = None
    evidence_ids: list[str] = Field(default_factory=list, alias="evidenceIds")
    recommendation: str | None = None


class StructuredAIInsightsResponse(BaseModel):
    model_config = {"populate_by_name": True}

    scope: AIInsightScope
    target_ref: str | None = Field(default=None, alias="targetRef")
    status: AIInsightStatus
    input_hash: str = Field(default="", alias="inputHash")
    generated_at: datetime | None = Field(default=None, alias="generatedAt")
    schema_version: str = Field(default="1.0", alias="schemaVersion")
    policy_version: str = Field(default="1.0", alias="policyVersion")
    generation_config_version: str = Field(default="1.0", alias="generationConfigVersion")
    insights: list[AIInsightItem] = Field(default_factory=list)
    fallback_reason: str | None = Field(default=None, alias="fallbackReason")


class LLMInsightItemRaw(BaseModel):
    insight_id: str
    assessment_ref: str | None = None
    type: str
    interpretation: str
    explanation: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    recommendation: str | None = None


class LLMInsightsOutputRaw(BaseModel):
    insights: list[LLMInsightItemRaw] = Field(default_factory=list)
