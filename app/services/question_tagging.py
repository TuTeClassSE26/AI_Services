"""Assign each extracted stem to one catalog knowledge node and a cognitive level."""

from __future__ import annotations

from uuid import UUID

from app.clients.openai_client import OpenAIClient
from app.schemas.question_tagging import (
    CognitiveLevel,
    QuestionTagBatch,
    QuestionTaggingRequest,
    QuestionTaggingResult,
    QuestionTagSuggestion,
)

_SYSTEM = """Bạn gắn thẻ cho từng câu hỏi theo đúng danh mục được cung cấp.
Chỉ được chọn knowledgeNodeId có trong danh mục. Không bịa mã.
cognitiveLevel chỉ là Recognize (nhận biết), Understand (thông hiểu), Apply (vận dụng) hoặc ApplyHigh (vận dụng cao).
Chỉ chọn ApplyHigh khi câu cần nhiều bước hoặc cách giải không theo mẫu (đặt ẩn phụ, bất đẳng thức, tham số, chứng minh hình nhiều bước, bài toán thực tế phức hợp); bài vận dụng một công thức hay một mô hình quen thuộc là Apply.
confidence là số từ 0 đến 1. Nếu câu không đủ thông tin để chọn một kiến thức, để knowledgeNodeId null và confidence dưới 0.7.
Không giải bài và không chấm điểm."""


def normalize_tags(
    request: QuestionTaggingRequest,
    raw: QuestionTagBatch,
) -> QuestionTaggingResult:
    """Drop ids outside the catalog and incomplete decisions."""
    allowed = {item.knowledge_node_id for item in request.catalog}
    by_id = {item.question_id: item for item in raw.tags}
    tags: list[QuestionTagSuggestion] = []
    for question in request.questions:
        suggestion = by_id.get(question.question_id)
        tags.append(_clean(question.question_id, suggestion, allowed))
    return QuestionTaggingResult(tags=tags)


def _clean(
    question_id: UUID,
    suggestion: QuestionTagSuggestion | None,
    allowed: set[UUID],
) -> QuestionTagSuggestion:
    if suggestion is None:
        return QuestionTagSuggestion(question_id=question_id)
    node_id = suggestion.knowledge_node_id
    level = suggestion.cognitive_level
    confidence = suggestion.confidence
    if node_id not in allowed or level not in CognitiveLevel or confidence is None:
        return QuestionTagSuggestion(question_id=question_id)
    bounded = min(1.0, max(0.0, float(confidence)))
    return QuestionTagSuggestion(
        question_id=question_id,
        knowledge_node_id=node_id,
        cognitive_level=level,
        confidence=round(bounded, 3),
    )


async def tag_questions(
    request: QuestionTaggingRequest,
    client: OpenAIClient,
) -> QuestionTaggingResult:
    """Ask the model to tag each stem using only the supplied catalog."""

    if not request.questions or not request.catalog:
        return QuestionTaggingResult(tags=[])
    catalog = [
        {
            "knowledgeNodeId": str(item.knowledge_node_id),
            "chapter": item.chapter_name,
            "lesson": item.lesson_name,
            "knowledge": item.knowledge_name,
            "requirement": item.requirement,
        }
        for item in request.catalog
    ]
    stems = [
        {"questionId": str(item.question_id), "stem": item.stem[:1500]}
        for item in request.questions
    ]
    raw = await client.create_structured_completion(
        messages=[
            {"role": "system", "content": _SYSTEM},
            {
                "role": "user",
                "content": f"Danh mục:\n{catalog}\n\nCâu hỏi:\n{stems}",
            },
        ],
        response_model=QuestionTagBatch,
        temperature=0.0,
    )
    return normalize_tags(request, raw)
