"""One-shot curriculum tags for extracted exam questions."""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CognitiveLevel(StrEnum):
    """Bloom level the tagger may assign to a question stem."""

    RECOGNIZE = "Recognize"
    UNDERSTAND = "Understand"
    APPLY = "Apply"
    APPLY_HIGH = "ApplyHigh"


class _CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class QuestionTagCatalogItem(_CamelModel):
    """One curriculum node the model is allowed to choose."""

    knowledge_node_id: UUID = Field(alias="knowledgeNodeId")
    chapter_name: str = Field(alias="chapterName")
    lesson_name: str = Field(alias="lessonName")
    knowledge_name: str = Field(alias="knowledgeName")
    requirement: str | None = None


class QuestionTagStem(_CamelModel):
    """Question text sent to the tagger. Answers are not included."""

    question_id: UUID = Field(alias="questionId")
    stem: str


class QuestionTaggingRequest(_CamelModel):
    """Catalog plus the stems to tag in one call."""

    catalog: list[QuestionTagCatalogItem]
    questions: list[QuestionTagStem]


class QuestionTagSuggestion(_CamelModel):
    """One suggested curriculum tag for a question."""

    question_id: UUID = Field(alias="questionId")
    knowledge_node_id: UUID | None = Field(default=None, alias="knowledgeNodeId")
    cognitive_level: CognitiveLevel | None = Field(default=None, alias="cognitiveLevel")
    confidence: float | None = None


class QuestionTaggingResult(_CamelModel):
    """Tags returned to the backend for the submitted questions."""

    tags: list[QuestionTagSuggestion] = Field(default_factory=list)


class QuestionTagBatch(_CamelModel):
    """Structured model output. The model may only use ids from the catalog."""

    tags: list[QuestionTagSuggestion] = Field(default_factory=list)
