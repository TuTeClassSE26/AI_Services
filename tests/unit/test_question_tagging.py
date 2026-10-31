from uuid import uuid4

from app.schemas.question_tagging import (
    CognitiveLevel,
    QuestionTagBatch,
    QuestionTagCatalogItem,
    QuestionTaggingRequest,
    QuestionTagStem,
    QuestionTagSuggestion,
)
from app.services.question_tagging import normalize_tags


def test_unknown_node_and_low_confidence_are_not_treated_as_confirmed_ids():
    known = uuid4()
    other = uuid4()
    question_ok = uuid4()
    question_unknown = uuid4()
    question_low = uuid4()
    request = QuestionTaggingRequest(
        catalog=[
            QuestionTagCatalogItem(
                knowledge_node_id=known,
                chapter_name="Hình học",
                lesson_name="Đường tròn",
                knowledge_name="Tiếp tuyến",
            )
        ],
        questions=[
            QuestionTagStem(question_id=question_ok, stem="Câu chắc"),
            QuestionTagStem(question_id=question_unknown, stem="Câu lệch"),
            QuestionTagStem(question_id=question_low, stem="Câu chưa chắc"),
        ],
    )
    raw = QuestionTagBatch(
        tags=[
            QuestionTagSuggestion(
                question_id=question_ok,
                knowledge_node_id=known,
                cognitive_level=CognitiveLevel.APPLY,
                confidence=0.91,
            ),
            QuestionTagSuggestion(
                question_id=question_unknown,
                knowledge_node_id=other,
                cognitive_level=CognitiveLevel.RECOGNIZE,
                confidence=0.95,
            ),
            QuestionTagSuggestion(
                question_id=question_low,
                knowledge_node_id=known,
                cognitive_level=CognitiveLevel.UNDERSTAND,
                confidence=0.4,
            ),
        ]
    )

    result = normalize_tags(request, raw)

    assert result.tags[0].knowledge_node_id == known
    assert result.tags[0].confidence == 0.91
    assert result.tags[1].knowledge_node_id is None
    assert result.tags[2].knowledge_node_id == known
    assert result.tags[2].confidence == 0.4
