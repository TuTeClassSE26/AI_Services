"""One-shot curriculum tags for extracted exam questions."""

from __future__ import annotations

from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CognitiveLevel(str, Enum):
    RECOGNIZE = "Recognize"
    UNDERSTAND = "Understand"
    APPLY = "Apply"


class _CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class QuestionTagCatalogItem(_CamelModel):
    knowledge_node_id: UUID = Field(alias="knowledgeNodeId")
    chapter_name: str = Field(alias="chapterName")
    lesson_name: str = Field(alias="lessonName")
    knowledge_name: str = Field(alias="knowledgeName")
    requirement: str | None = None


class QuestionTagStem(_CamelModel):
    question_id: UUID = Field(alias="questionId")
    stem: str


class QuestionTaggingRequest(_CamelModel):
    catalog: list[QuestionTagCatalogItem]
    questions: list[QuestionTagStem]


class QuestionTagSuggestion(_CamelModel):
    question_id: UUID = Field(alias="questionId")
    knowledge_node_id: UUID | None = Field(default=None, alias="knowledgeNodeId")
    cognitive_level: CognitiveLevel | None = Field(default=None, alias="cognitiveLevel")
    confidence: float | None = None


class QuestionTaggingResult(_CamelModel):
    tags: list[QuestionTagSuggestion] = Field(default_factory=list)


class QuestionTagBatch(_CamelModel):
    """Structured model output. The model may only use ids from the catalog."""

    tags: list[QuestionTagSuggestion] = Field(default_factory=list)
