"""Unit tests for assignment generation. No live OpenAI or Postgres calls."""

import pytest
from app.core.config import Settings
from app.core.exceptions import PermanentJobError
from app.schemas.assignment_generation import (
    Difficulty,
    DifficultyDistribution,
    EssayBatchDraft,
    EssayDraft,
    GeneratedEssay,
    GeneratedMcq,
    McqBatchDraft,
    McqBatchDraftWithSolution,
    McqChoice,
    McqDraft,
    McqDraftWithSolution,
    QuestionDistribution,
    QuestionKind,
    SequencedEssayDraft,
    SequencedMcqDraft,
    SequencedMcqDraftWithSolution,
    TeacherRequest,
    TrueFalseDraft,
    TrueFalseStatementDraft,
    VerificationStatus,
)
from app.schemas.chunk import (
    ChunkPayload,
    SemanticCheckpoint,
    SolutionMethod,
)
from app.services.assignment_generation.blueprint import BlueprintError, build_blueprint
from app.services.assignment_generation.context_builder import (
    GenerationContext,
    build_generation_context,
    select_generation_context,
)
from app.services.assignment_generation.generators import _batch_messages, _messages
from app.services.assignment_generation.llm_review_fix import (
    EssayReviewFixResult,
    EssaySolveResult,
    McqReviewFixResult,
)
from app.services.assignment_generation.pipeline import (
    OPENAI_PROMPT_REJECTED,
    AssignmentGenerationPipeline,
)
from app.services.assignment_generation.quality_gate import NO_COMPATIBLE_CHECKER
from app.services.assignment_generation.verifiers import (
    accept_true_false_unchecked,
    check_essay_reference,
    verify_essay,
    verify_mcq,
    verify_true_false,
)
from app.services.essay_grading.retrieval_service import (
    RetrievalResultItem,
    lesson_phrase_tokens,
    requirement_match_tokens,
    title_matches_requirement,
    tokenize_topic_filters,
)
from app.services.essay_grading.rubric_generator import GeneratedRubricResult
from pydantic import BaseModel, ValidationError


def _request(**overrides: object) -> TeacherRequest:
    payload = {
        "subject": "Toán",
        "grade": 10,
        "chapter": "Phương trình",
        "topics": ["quadratic_equation"],
        "question_count": 10,
        "question_distribution": {"mcq": 4, "true_false": 3, "essay": 3},
        "difficulty_distribution": {"easy": 0.3, "medium": 0.5, "hard": 0.2},
        "total_score": 10,
    }
    payload.update(overrides)
    return TeacherRequest.model_validate(payload)


def _blueprint_slot():
    return build_blueprint(
        _request(
            question_count=1,
            question_distribution={"mcq": 1, "true_false": 0, "essay": 0},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=1,
        )
    )[0]


def _system_point_choices() -> list[McqChoice]:
    return [
        McqChoice(label="A", content="Hệ có nghiệm là $(2, 0)$."),
        McqChoice(label="B", content="Hệ có nghiệm là $(1, 1)$."),
        McqChoice(label="C", content="Hệ có nghiệm là $(0, 2)$."),
        McqChoice(label="D", content="Hệ có nghiệm là $(0, 0)$."),
    ]


def _half_plane_method(algebra: str, side: str) -> SolutionMethod:
    return SolutionMethod(
        method_id="M01",
        method_name="Miền nghiệm",
        checkpoints=[
            SemanticCheckpoint(step_order=1, name="Đổi dạng", expected_outcome=algebra),
            SemanticCheckpoint(step_order=2, name="Kết luận", expected_outcome=side),
        ],
    )


def _quadratic_choices() -> list[McqChoice]:
    return [
        McqChoice(label="A", content="x = 1, 6"),
        McqChoice(label="B", content="x = 2, 3"),
        McqChoice(label="C", content="x = -2, -3"),
        McqChoice(label="D", content="Vô nghiệm"),
    ]


def test_blueprint_allocates_counts_difficulty_and_score() -> None:
    slots = build_blueprint(_request())

    assert len(slots) == 10
    assert [slot.question_type for slot in slots].count(QuestionKind.MCQ) == 4
    assert [slot.question_type for slot in slots].count(QuestionKind.TRUE_FALSE) == 3
    assert [slot.question_type for slot in slots].count(QuestionKind.ESSAY) == 3
    assert [slot.difficulty for slot in slots].count(Difficulty.EASY) == 3
    assert [slot.difficulty for slot in slots].count(Difficulty.MEDIUM) == 5
    assert [slot.difficulty for slot in slots].count(Difficulty.HARD) == 2
    assert round(sum(slot.score for slot in slots), 2) == 10
    assert all(slot.requires_visual is False for slot in slots)


def test_blueprint_uses_largest_remainder_for_cents() -> None:
    slots = build_blueprint(
        _request(
            question_count=3,
            question_distribution={"mcq": 3, "true_false": 0, "essay": 0},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=10,
        )
    )

    assert [slot.score for slot in slots] == [3.34, 3.33, 3.33]
    assert round(sum(slot.score for slot in slots), 2) == 10


def test_blueprint_follows_question_plan_for_each_topic() -> None:
    slots = build_blueprint(
        _request(
            topics=["Hàm số", "Vectơ"],
            question_count=3,
            question_distribution={"mcq": 2, "true_false": 0, "essay": 1},
            difficulty_distribution={"easy": 1 / 3, "medium": 2 / 3, "hard": 0},
            question_plan=[
                {"topic": "Hàm số", "questionType": "mcq", "difficulty": "easy"},
                {"topic": "Hàm số", "questionType": "mcq", "difficulty": "medium"},
                {"topic": "Vectơ", "questionType": "essay", "difficulty": "medium"},
            ],
        )
    )

    assert [(slot.topic, slot.question_type, slot.difficulty) for slot in slots] == [
        ("Hàm số", QuestionKind.MCQ, Difficulty.EASY),
        ("Hàm số", QuestionKind.MCQ, Difficulty.MEDIUM),
        ("Vectơ", QuestionKind.ESSAY, Difficulty.MEDIUM),
    ]
    assert round(sum(slot.score for slot in slots), 2) == 10


def test_question_plan_must_match_distribution() -> None:
    with pytest.raises(ValidationError):
        _request(
            question_count=1,
            question_distribution={"mcq": 1, "true_false": 0, "essay": 0},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            question_plan=[
                {"topic": "Hàm số", "questionType": "essay", "difficulty": "easy"},
            ],
        )


def test_blueprint_rejects_a_count_mismatch() -> None:
    request = TeacherRequest.model_construct(
        subject="Toán",
        grade=10,
        chapter=None,
        topics=["quadratic_equation"],
        question_count=10,
        question_distribution=QuestionDistribution(mcq=1, true_false=1, essay=1),
        difficulty_distribution=DifficultyDistribution(easy=0.3, medium=0.5, hard=0.2),
        total_score=10,
        lesson_context=None,
        question_plan=None,
    )

    with pytest.raises(BlueprintError):
        build_blueprint(request)


def test_difficulty_distribution_must_sum_to_one() -> None:
    with pytest.raises(ValidationError):
        DifficultyDistribution(easy=0.5, medium=0.5, hard=0.5)


def test_context_keeps_methods_and_sample_problem() -> None:
    context = select_generation_context(
        [
            _item("c1", "M01", "Delta", "SECRET PROBLEM ONE", ["sai dấu"]),
            _item("c2", "M02", "Phân tích nhân tử", "SECRET PROBLEM TWO", []),
        ]
    )

    assert "Delta" in context.prompt_text
    assert "Phân tích nhân tử" in context.prompt_text
    assert "sai dấu" in context.prompt_text
    assert "SECRET PROBLEM ONE" in context.prompt_text
    assert "SECRET PROBLEM TWO" in context.prompt_text
    assert "OUTCOME 2x + 3y > 6" not in context.prompt_text
    assert "x=2 hoặc x=3" not in context.prompt_text
    assert context.source_problems == ["SECRET PROBLEM ONE", "SECRET PROBLEM TWO"]
    assert context.chunk_ids == ["c1", "c2"]


def test_strip_sequence_prefix_from_student_stem() -> None:
    from app.services.assignment_generation.generators import (
        _BATCH_DIVERSITY,
        strip_sequence_prefix,
    )

    assert "sequence field" in _BATCH_DIVERSITY
    assert (
        strip_sequence_prefix("sequence 4: Từ hai điểm quan sát $A$ và $B$.")
        == "Từ hai điểm quan sát $A$ và $B$."
    )
    assert strip_sequence_prefix("Tính $\\sin 30^\\circ$.") == "Tính $\\sin 30^\\circ$."


def test_batch_prompt_uses_cognitive_level_label() -> None:
    slot = _blueprint_slot()
    user = _batch_messages("system", [slot], {slot.sequence: GenerationContext()})[1][
        "content"
    ]
    assert isinstance(user, str)
    assert "mức độ: Nhận biết" in user
    assert "độ khó: easy" not in user


def test_batch_messages_include_concept_diversity_hints() -> None:
    slot = _blueprint_slot()
    other = slot.model_copy(update={"sequence": 2, "topic": "vectơ"})
    contexts = {
        slot.sequence: GenerationContext(
            chunk_ids=["c1"],
            prompt_text="Chunk: c1\nMethod: M01\nConcept: Parabol mở xuống\nSample problem: Đề A",
            source_problems=["Đề A"],
        ),
        2: GenerationContext(
            chunk_ids=["c2"],
            prompt_text="Chunk: c2\nMethod: M02\nConcept: Tổng vectơ\nSample problem: Đề B",
            source_problems=["Đề B"],
        ),
    }
    user = _batch_messages("system", [slot, other], contexts)[1]["content"]
    assert isinstance(user, str)
    assert "Gợi ý phân tán dạng bài" in user
    assert "Parabol mở xuống" in user
    assert "Tổng vectơ" in user
    assert "Kiến thức tham khảo dùng chung" not in user
    assert (
        user.index("sequence=1")
        < user.index("Parabol mở xuống")
        < user.index("sequence=2")
    )
    assert user.index("sequence=2") < user.index("Tổng vectơ")


def test_tokenize_topic_filters_splits_comma_topics() -> None:
    assert tokenize_topic_filters(
        "Hàm số, đồ thị, Phương pháp tọa độ trong mặt phẳng, Đại số tổ hợp"
    ) == [
        "Hàm số",
        "đồ thị",
        "Phương pháp tọa độ trong mặt phẳng",
        "Đại số tổ hợp",
    ]
    assert tokenize_topic_filters(None) is None
    assert tokenize_topic_filters("   ") is None


_GRADE10_LESSONS = (
    (
        "B5",
        "Chương 3: Hệ thức lượng trong tam giác",
        "Bài 5: Giá trị lượng giác của một góc từ 0° đến 180°",
    ),
    (
        "B6",
        "Chương 3: Hệ thức lượng trong tam giác",
        "Bài 6: Hệ thức lượng trong tam giác",
    ),
    ("B7", "Chương 4: Vectơ", "Bài 7: Các khái niệm mở đầu"),
    ("B8", "Chương 4: Vectơ", "Bài 8: Tổng và hiệu của hai vectơ"),
    ("B9", "Chương 4: Vectơ", "Bài 9: Tích của một vectơ với một số"),
    ("B10", "Chương 4: Vectơ", "Bài 10: Vectơ trong mặt phẳng tọa độ"),
    ("B11", "Chương 4: Vectơ", "Bài 11: Tích vô hướng của hai vectơ"),
    (
        "B20",
        "Chương 7: Phương pháp tọa độ trong mặt phẳng",
        "Bài 20: Đường thẳng trong mặt phẳng tọa độ",
    ),
    (
        "B21",
        "Chương 7: Phương pháp tọa độ trong mặt phẳng",
        "Bài 21: Đường tròn trong mặt phẳng tọa độ",
    ),
    (
        "B2",
        "Chương 1: Mệnh đề và tập hợp",
        "Bài 2: Tập hợp và các phép toán trên tập hợp",
    ),
)


def _matched_lessons(requirement: str) -> set[str]:
    tokens = lesson_phrase_tokens(requirement)
    return {
        name
        for name, topic, sub_topic in _GRADE10_LESSONS
        if title_matches_requirement(topic, sub_topic, tokens)
    }


def test_requirement_phrases_select_the_lesson_not_the_chapter() -> None:
    cases = {
        "Nhận biết được giá trị lượng giác của một góc từ 0° đến 180°.": {"B5"},
        "Giá trị lượng giác của góc từ 0° đến 180°.": {"B5"},
        "Tính tích vô hướng của hai vectơ.": {"B11"},
        "Tích vô hướng của hai vectơ.": {"B11"},
        "Thực hiện phép nhân vectơ với một số.": {"B9"},
        "Tích một số với vectơ.": {"B9"},
        "Thực hiện được tích của một vectơ với một số.": {"B9"},
        "Tìm tọa độ của vectơ.": {"B10"},
        "Xác định tọa độ của một vectơ.": {"B10"},
        "Nhận biết khái niệm vectơ.": {"B7"},
        "Nhận biết được khái niệm vectơ.": {"B7"},
        "Thực hiện được các phép toán trên vectơ: tổng và hiệu hai vectơ.": {"B8"},
        "Thực hiện được các phép toán trên vectơ: tích của một số với vectơ": {"B9"},
    }
    for requirement, expected in cases.items():
        assert _matched_lessons(requirement) == expected, requirement


def test_lesson_phrase_drops_the_framing_before_the_colon() -> None:
    tokens = lesson_phrase_tokens(
        "Thực hiện được các phép toán trên vectơ: tích của một số với vectơ"
    )

    assert tokens == ["tích", "số", "vectơ"]
    assert lesson_phrase_tokens(
        "Tích vô hướng của hai vectơ."
    ) == requirement_match_tokens("Tích vô hướng của hai vectơ.")


def test_context_keeps_title_match_below_similarity_floor() -> None:
    tokens = lesson_phrase_tokens(
        "Thực hiện được các phép toán trên vectơ: tổng và hiệu hai vectơ."
    )
    matched = _item(
        "c1",
        "M1",
        "Quy tắc",
        "Đề vectơ",
        [],
        score=0.4,
        topic="Chương 4: Vectơ",
        sub_topic="Bài 8: Tổng và hiệu của hai vectơ",
    )
    missed = _item(
        "c2",
        "M2",
        "Khác",
        "Đề lệch",
        [],
        score=0.4,
        topic="Chương 9: Xác suất",
        sub_topic="Bài 26: Biến cố",
    )

    context = select_generation_context([matched, missed], match_tokens=tokens)

    assert context.chunk_ids == ["c1"]
    assert "Đề lệch" not in context.prompt_text


def test_same_lesson_fills_before_same_chapter_and_other_chapters() -> None:
    tokens = lesson_phrase_tokens(
        "Thực hiện được các phép toán trên vectơ: tích của một số với vectơ"
    )
    lesson_chunks = [
        _item(
            f"b9-{index}",
            f"M9{index}",
            "Tích",
            f"Đề bài 9 số {index}",
            [],
            score=0.4,
            doc_id=f"doc-b9-{index}",
            topic="Chương 4: Vectơ",
            sub_topic="Bài 9: Tích của một vectơ với một số",
        )
        for index in range(3)
    ]
    other = _item(
        "b2",
        "M2",
        "Tập hợp",
        "Đề tập hợp",
        [],
        score=0.99,
        doc_id="doc-b2",
        topic="Chương 1: Mệnh đề và tập hợp",
        sub_topic="Bài 2: Tập hợp và các phép toán trên tập hợp",
    )

    context = select_generation_context([other, *lesson_chunks], match_tokens=tokens)

    assert context.chunk_ids == ["b9-0", "b9-1", "b9-2"]
    assert "Đề tập hợp" not in context.prompt_text
    assert "x=2 hoặc x=3" not in context.prompt_text


def test_same_chapter_fills_a_free_slot_before_another_chapter() -> None:
    tokens = lesson_phrase_tokens(
        "Thực hiện được các phép toán trên vectơ: tích của một số với vectơ"
    )
    lesson = _item(
        "b9",
        "M9",
        "Tích",
        "Đề bài 9",
        [],
        score=0.4,
        topic="Chương 4: Vectơ",
        sub_topic="Bài 9: Tích của một vectơ với một số",
    )
    same_chapter = _item(
        "b8",
        "M8",
        "Tổng",
        "Đề cùng chương",
        [],
        score=0.2,
        topic="Chương 4: Vectơ",
        sub_topic="Bài 8: Tổng và hiệu của hai vectơ",
    )
    other_high = _item(
        "b2",
        "M2",
        "Tập hợp",
        "Đề chương khác",
        [],
        score=0.9,
        topic="Chương 1: Mệnh đề và tập hợp",
        sub_topic="Bài 2: Tập hợp và các phép toán trên tập hợp",
    )
    other_low = _item(
        "b6",
        "M6",
        "Lượng",
        "Đề dưới ngưỡng",
        [],
        score=0.64,
        topic="Chương 3: Hệ thức lượng trong tam giác",
        sub_topic="Bài 6: Hệ thức lượng trong tam giác",
    )

    context = select_generation_context(
        [other_high, same_chapter, other_low, lesson],
        match_tokens=tokens,
    )

    assert context.chunk_ids == ["b9", "b8", "b2"]
    assert "Đề dưới ngưỡng" not in context.prompt_text


def test_other_chapter_below_the_floor_leaves_a_short_context() -> None:
    tokens = lesson_phrase_tokens(
        "Thực hiện được các phép toán trên vectơ: tích của một số với vectơ"
    )
    lesson = _item(
        "b9",
        "M9",
        "Tích",
        "Đề bài 9",
        [],
        score=0.4,
        topic="Chương 4: Vectơ",
        sub_topic="Bài 9: Tích của một vectơ với một số",
    )
    other_low = _item(
        "b2",
        "M2",
        "Tập hợp",
        "Đề tập hợp",
        [],
        score=0.64,
        topic="Chương 1: Mệnh đề và tập hợp",
        sub_topic="Bài 2: Tập hợp và các phép toán trên tập hợp",
    )

    context = select_generation_context([other_low, lesson], match_tokens=tokens)

    assert context.chunk_ids == ["b9"]


def test_same_lesson_prefers_distinct_doc_ids_before_duplicates() -> None:
    tokens = lesson_phrase_tokens("Tích của một vectơ với một số")
    items = [
        _item(
            "a1",
            "M1",
            "Tích",
            "Đề A1",
            [],
            score=0.4,
            doc_id="doc-a",
            topic="Chương 4: Vectơ",
            sub_topic="Bài 9: Tích của một vectơ với một số",
        ),
        _item(
            "a2",
            "M2",
            "Tích",
            "Đề A2",
            [],
            score=0.4,
            doc_id="doc-a",
            topic="Chương 4: Vectơ",
            sub_topic="Bài 9: Tích của một vectơ với một số",
        ),
        _item(
            "a3",
            "M3",
            "Tích",
            "Đề A3",
            [],
            score=0.4,
            doc_id="doc-a",
            topic="Chương 4: Vectơ",
            sub_topic="Bài 9: Tích của một vectơ với một số",
        ),
        _item(
            "b1",
            "M4",
            "Tích",
            "Đề B1",
            [],
            score=0.3,
            doc_id="doc-b",
            topic="Chương 4: Vectơ",
            sub_topic="Bài 9: Tích của một vectơ với một số",
        ),
    ]

    context = select_generation_context(items, match_tokens=tokens)

    assert context.chunk_ids == ["a1", "b1", "a2"]


def test_without_a_lesson_match_same_chapter_still_comes_first() -> None:
    tokens = lesson_phrase_tokens(
        "Thực hiện được các phép toán trên vectơ: tích của một số với vectơ"
    )
    same_chapter = _item(
        "b8",
        "M8",
        "Tổng",
        "Đề cùng chương",
        [],
        score=0.2,
        topic="Chương 4: Vectơ",
        sub_topic="Bài 8: Tổng và hiệu của hai vectơ",
    )
    other_high = _item(
        "b2",
        "M2",
        "Tập hợp",
        "Đề chương khác",
        [],
        score=0.91,
        topic="Chương 1: Mệnh đề và tập hợp",
        sub_topic="Bài 2: Tập hợp và các phép toán trên tập hợp",
    )

    context = select_generation_context(
        [other_high, same_chapter],
        match_tokens=tokens,
        chapter_titles=["Chương 4: Vectơ"],
    )

    assert context.chunk_ids == ["b8", "b2"]


@pytest.mark.asyncio
async def test_generation_retrieves_requirement_keywords_once() -> None:
    class _Spy:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        async def retrieve_reference_rubrics(self, **kwargs: object) -> list[object]:
            self.calls.append(kwargs)
            return []

    spy = _Spy()
    topic = "Thực hiện được các phép toán trên vectơ: tổng và hiệu hai vectơ."
    slot = _blueprint_slot().model_copy(update={"topic": topic})
    await build_generation_context(spy, _request(), slot)

    assert len(spy.calls) == 3
    assert spy.calls[0]["topic_tokens"] == lesson_phrase_tokens(topic)
    assert spy.calls[0]["min_topic_hits"] == 2
    assert spy.calls[0]["distinctive_subtopic"] is True
    assert spy.calls[0]["top_k"] == 12
    assert spy.calls[0]["chapter_titles"] is None
    assert spy.calls[1]["chapter_titles"] == ["Phương trình"]
    assert spy.calls[1]["topic_tokens"] is None
    assert spy.calls[1]["distinctive_subtopic"] is False
    assert spy.calls[2]["topic_tokens"] is None
    assert spy.calls[2]["chapter_titles"] is None
    assert spy.calls[2]["distinctive_subtopic"] is False


@pytest.mark.asyncio
async def test_generation_skips_semantic_fallback_when_lesson_matches() -> None:
    topic = "Tìm tọa độ của vectơ."
    tokens = lesson_phrase_tokens(topic)
    lessons = [
        _item(
            f"b10-{index}",
            f"M10{index}",
            "Tọa độ",
            f"Đề tọa độ {index}",
            [],
            score=0.42,
            doc_id=f"doc-b10-{index}",
            topic="Chương 4: Vectơ",
            sub_topic="Bài 10: Vectơ trong mặt phẳng tọa độ",
        )
        for index in range(3)
    ]

    class _Spy:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        async def retrieve_reference_rubrics(self, **kwargs: object) -> list[object]:
            self.calls.append(kwargs)
            return lessons

    spy = _Spy()
    slot = _blueprint_slot().model_copy(update={"topic": topic})
    context = await build_generation_context(spy, _request(), slot)

    assert len(spy.calls) == 1
    assert spy.calls[0]["topic_tokens"] == tokens
    assert spy.calls[0]["distinctive_subtopic"] is True
    assert spy.calls[0]["top_k"] == 12
    assert context.chunk_ids == ["b10-0", "b10-1", "b10-2"]


@pytest.mark.asyncio
async def test_generation_fills_the_lesson_chapter_when_one_lesson_chunk_remains() -> (
    None
):
    topic = "Thực hiện được các phép toán trên vectơ: tích của một số với vectơ"
    lesson = _item(
        "b9",
        "M9",
        "Tích",
        "Đề bài 9",
        [],
        score=0.42,
        topic="Chương 4: Vectơ",
        sub_topic="Bài 9: Tích của một vectơ với một số",
    )

    class _Spy:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        async def retrieve_reference_rubrics(self, **kwargs: object) -> list[object]:
            self.calls.append(kwargs)
            if kwargs.get("distinctive_subtopic"):
                return [lesson]
            return []

    spy = _Spy()
    slot = _blueprint_slot().model_copy(update={"topic": topic})
    context = await build_generation_context(spy, _request(), slot)

    assert [call["chapter_titles"] for call in spy.calls] == [
        None,
        ["Chương 4: Vectơ"],
        None,
    ]
    assert spy.calls[0]["top_k"] == 12
    assert context.chunk_ids == ["b9"]


def test_context_prefers_distinct_doc_ids() -> None:
    items = [
        _item("c1", "M01", "A", "Đề 1", [], doc_id="doc-a"),
        _item("c2", "M02", "B", "Đề 2", [], doc_id="doc-a"),
        _item("c3", "M03", "C", "Đề 3", [], doc_id="doc-b"),
        _item("c4", "M04", "D", "Đề 4", [], doc_id="doc-c"),
    ]

    context = select_generation_context(items)

    assert context.chunk_ids == ["c1", "c3", "c4"]


def test_context_keeps_only_the_first_three_chunks() -> None:
    items = [
        _item(f"c{index}", f"M{index}", f"Cách {index}", f"Đề {index}", ["lỗi"])
        for index in range(1, 13)
    ]

    context = select_generation_context(items)

    assert context.chunk_ids == ["c1", "c2", "c3"]
    assert "Đề 3" in context.prompt_text
    assert "Đề 4" not in context.prompt_text


def test_context_skips_used_and_low_score_chunks() -> None:
    items = [
        _item(f"c{index}", f"M{index}", f"Cách {index}", f"Đề {index}", [])
        for index in range(1, 13)
    ]
    items.append(_item("low", "Mlow", "Yếu", "Đề yếu", [], score=0.4))

    context = select_generation_context(
        items, exclude_chunk_ids={f"c{index}" for index in range(1, 9)}
    )

    assert context.chunk_ids == ["c9", "c10", "c11"]
    assert "Đề yếu" not in context.prompt_text
    assert "c1" not in context.chunk_ids


def test_mcq_verifier_selects_the_solved_choice() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraft(
            stem="Nghiệm của phương trình x^2 - 5x + 6 = 0 là:",
            choices=_quadratic_choices(),
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.PASSED
    assert result.correct_labels == ["B"]


def test_mcq_verifier_rejects_equivalent_choices() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraft(
            stem="Nghiệm của phương trình x^2 - 5x + 6 = 0 là:",
            choices=[
                McqChoice(label="A", content="x = 2, 3"),
                McqChoice(label="B", content="x = 3, 2"),
                McqChoice(label="C", content="x = 1"),
                McqChoice(label="D", content="x = 0"),
            ],
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert result.correct_labels == []
    assert "equivalent choices" in result.reject_reasons


def test_mcq_verifier_rejects_when_no_choice_matches() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraft(
            stem="Nghiệm của phương trình x^2 - 5x + 6 = 0 là:",
            choices=[
                McqChoice(label="A", content="x = 1, 6"),
                McqChoice(label="B", content="x = -2, -3"),
                McqChoice(label="C", content="x = 0"),
                McqChoice(label="D", content="Vô nghiệm"),
            ],
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "no unique choice matches the solved roots" in result.reject_reasons


def test_point_inequality_with_no_satisfying_choice() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraft(
            stem="Chọn nghiệm của $3x + 5y < 20$?",
            choices=[
                McqChoice(label="A", content="$(2, 3)$"),
                McqChoice(label="B", content="$(1, 5)$"),
                McqChoice(label="C", content="$(0, 4)$"),
                McqChoice(label="D", content="$(5, 1)$"),
            ],
        ),
        [],
    )

    assert result.correct_labels == []
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "no unique choice satisfies the inequalities" in result.reject_reasons


def test_system_inequality_selects_the_checked_point() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem=r"Chọn nghiệm của hệ \(\begin{cases} 2x + 3y < 6 \\ x - y \geq 1 \end{cases}\)?",
            choices=_system_point_choices(),
            solution="Thử từng điểm.",
            model_answer="A",
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.PASSED
    assert result.correct_labels == ["A"]
    assert result.model_answer == "A"


def test_system_inequality_keeps_key_when_model_disagrees() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem=r"Chọn nghiệm của hệ \(\begin{cases} 2x + 3y < 6 \\ x - y \geq 1 \end{cases}\)?",
            choices=_system_point_choices(),
            solution="Thử từng điểm.",
            model_answer="B",
        ),
        [],
    )

    assert result.correct_labels == ["A"]
    assert result.model_answer == "B"
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "model answer disagrees with checked key" in result.reject_reasons


def test_half_plane_side_must_match_the_inequality() -> None:
    conflict = check_essay_reference(
        _half_plane_method("$y \\leq \\frac{3}{4}x - 3$", "nửa mặt phẳng bên trên"),
        "Miền nghiệm là nửa mặt phẳng bên trên.",
    )
    agree = check_essay_reference(
        _half_plane_method("$y \\leq \\frac{3}{4}x - 3$", "nửa mặt phẳng bên dưới"),
        "Miền nghiệm là nửa mặt phẳng bên dưới.",
    )

    assert conflict[0] == VerificationStatus.NEEDS_REVIEW
    assert "half-plane side contradicts the inequality" in conflict[1]
    assert agree == (VerificationStatus.PASSED, [])


def test_equivalent_inequality_forms_have_no_key() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem="Tìm miền nghiệm của $3x + 5y < 15$?",
            choices=[
                McqChoice(label="A", content=r"$y < 3 - \frac{3}{5}x$"),
                McqChoice(label="B", content=r"$y < \frac{15 - 3x}{5}$"),
                McqChoice(label="C", content=r"$y > \frac{15 - 3x}{5}$"),
                McqChoice(label="D", content=r"$y > 3 - \frac{3}{5}x$"),
            ],
            solution="Rút y.",
            model_answer="B",
        ),
        [],
    )

    assert result.correct_labels == []
    assert result.model_answer == "B"
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "equivalent choices" in result.reject_reasons


def test_unique_rearranged_inequality_fills_the_checked_label() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem="Tìm miền nghiệm của $3x + 5y < 15$?",
            choices=[
                McqChoice(label="A", content=r"$y < \frac{15 - 3x}{5}$"),
                McqChoice(label="B", content=r"$y > \frac{15 - 3x}{5}$"),
                McqChoice(label="C", content=r"$y < 15 - 3x$"),
                McqChoice(label="D", content=r"$y \le \frac{15 - 3x}{5}$"),
            ],
            solution="Rút y.",
            model_answer="A",
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.PASSED
    assert result.correct_labels == ["A"]


def _power_system_stem() -> str:
    return (
        r"Giải hệ $2^{2}x+3y-5\le 0$ và $-4x+6y+2>0$. "
        r"Hãy chọn tập các cặp $(x,y)$ thỏa mãn cả hai bất phương trình."
    )


def _power_system_choices() -> list[McqChoice]:
    return [
        McqChoice(
            label="A",
            content=(
                r"Tập các $(x,y)$ sao cho $y\le \dfrac{5-4x}{3}$ "
                r"và $y>\dfrac{4x-2}{6}$."
            ),
        ),
        McqChoice(
            label="B",
            content=(
                r"Tập các $(x,y)$ sao cho $y\le \dfrac{5-4x}{3}$ "
                r"và $y>\dfrac{2-4x}{6}$."
            ),
        ),
        McqChoice(
            label="C",
            content=(
                r"Tập các $(x,y)$ sao cho $y\le \dfrac{5-4x}{3}$ "
                r"và $y>\dfrac{4x+2}{6}$."
            ),
        ),
        McqChoice(
            label="D",
            content=(
                r"Tập các $(x,y)$ sao cho $y< \dfrac{5-4x}{3}$ "
                r"và $y\ge \dfrac{4x-2}{6}$."
            ),
        ),
    ]


def test_constant_power_system_selects_the_checked_bundle() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem=_power_system_stem(),
            choices=_power_system_choices(),
            solution="Rút y.",
            model_answer="A",
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.PASSED
    assert result.correct_labels == ["A"]
    assert result.model_answer == "A"


def test_equivalent_system_bundles_have_no_key() -> None:
    choices = _power_system_choices()
    choices[1] = McqChoice(
        label="B",
        content=(
            r"Tập các $(x,y)$ sao cho $y>\dfrac{4x-2}{6}$ "
            r"và $y\le \dfrac{5-4x}{3}$."
        ),
    )
    result = verify_mcq(
        _blueprint_slot(),
        McqDraft(
            stem=_power_system_stem(),
            choices=choices,
        ),
        [],
    )

    assert result.correct_labels == []
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "equivalent choices" in result.reject_reasons


def test_system_bundle_keeps_key_when_model_disagrees() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem=_power_system_stem(),
            choices=_power_system_choices(),
            solution="Rút y.",
            model_answer="B",
        ),
        [],
    )

    assert result.correct_labels == ["A"]
    assert result.model_answer == "B"
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "model answer disagrees with checked key" in result.reject_reasons


def test_quadratic_term_stays_without_a_checker() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem=(
                r"Cho hệ (1) $2x-3y+1\le 0$; (2) $-x+y^2-2<0$. "
                r"Hãy xác định xem đây có phải là một hệ bất phương trình bậc nhất hai ẩn không?"
            ),
            choices=[
                McqChoice(
                    label="A",
                    content="Có, vì mỗi biểu thức chỉ chứa các biến bậc nhất.",
                ),
                McqChoice(
                    label="B",
                    content=r"Không, vì bất phương trình (2) chứa hạng tử $y^2$ là bậc hai.",
                ),
                McqChoice(
                    label="C",
                    content="Có, vì chỉ cần bất phương trình (1) là bậc nhất là đủ.",
                ),
                McqChoice(
                    label="D",
                    content="Không, vì bất phương trình (1) có số hằng số nên không phải bậc nhất.",
                ),
            ],
            solution="Hạng tử bậc hai.",
            model_answer="B",
        ),
        [],
    )

    assert result.correct_labels == []
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "no compatible checker" in result.reject_reasons


def test_writer_prompt_keeps_the_region_task() -> None:
    context = GenerationContext(prompt_text=r"Common error: Nhầm $2^2x$ với $x^2$.")
    essay = _blueprint_slot().model_copy(update={"question_type": QuestionKind.ESSAY})
    user = _messages("system", essay, context)[1]["content"]
    assert isinstance(user, str)

    assert "Lỗi thường gặp chỉ dùng để tạo lựa chọn sai" in user
    assert "Đề vẫn yêu cầu giải hoặc mô tả miền nghiệm" in user
    assert "Không yêu cầu vẽ hình hay giao diện" in user
    assert r"Nhầm $2^2x$" in user


def test_half_plane_description_keeps_the_checked_side() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem=r"Chọn miền nghiệm của hệ $2x + 3y > 6$ và $4x - y \le 5$?",
            choices=[
                McqChoice(
                    label="A",
                    content=(
                        r"Miền nằm trên đường thẳng \( 2x + 3y = 6 \) "
                        r"và dưới đường thẳng \( 4x - y = 5 \)"
                    ),
                ),
                McqChoice(
                    label="B",
                    content=(
                        r"Miền nằm dưới đường thẳng \( 2x + 3y = 6 \) "
                        r"và trên đường thẳng \( 4x - y = 5 \)"
                    ),
                ),
                McqChoice(
                    label="C",
                    content=(
                        r"Miền nằm trên cả hai đường thẳng \( 2x + 3y = 6 \) "
                        r"và \( 4x - y = 5 \)"
                    ),
                ),
                McqChoice(
                    label="D",
                    content=(
                        r"Miền nằm dưới cả hai đường thẳng \( 2x + 3y = 6 \) "
                        r"và \( 4x - y = 5 \)"
                    ),
                ),
            ],
            solution="Xét từng đường.",
            model_answer="A",
        ),
        [],
    )

    assert result.correct_labels == ["C"]
    assert result.model_answer == "A"
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "model answer disagrees with checked key" in result.reject_reasons


def test_below_a_lower_bound_needs_review() -> None:
    method = SolutionMethod(
        method_id="M01",
        method_name="Miền nghiệm",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Đường 1",
                expected_outcome=r"$y > \frac{6 - 2x}{3}$",
            ),
            SemanticCheckpoint(
                step_order=2,
                name="Đường 2",
                expected_outcome=r"$y \ge x - 4$",
            ),
            SemanticCheckpoint(
                step_order=3,
                name="Phía",
                expected_outcome=(
                    "Vẽ đường thẳng $y = x - 4$ "
                    "và chọn nửa mặt phẳng dưới đường thẳng."
                ),
            ),
        ],
    )

    status, reasons = check_essay_reference(method, "Miền nghiệm là giao của hai miền.")

    assert status == VerificationStatus.NEEDS_REVIEW
    assert "half-plane side contradicts the inequality" in reasons


def test_weak_inequality_cannot_drop_its_boundary() -> None:
    status, reasons = check_essay_reference(
        _half_plane_method(r"$x - y \le 4$", "Biểu diễn đường biên."),
        r"Không lấy đường biên $x - y = 4$.",
    )

    assert status == VerificationStatus.NEEDS_REVIEW
    assert "boundary inclusion contradicts the inequality" in reasons


def test_strict_line_may_exclude_its_own_boundary() -> None:
    method = SolutionMethod(
        method_id="M01",
        method_name="Miền nghiệm",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Đường 1",
                expected_outcome=(r"$2x + 3y > 6$. Không lấy biên $2x + 3y = 6$."),
            ),
            SemanticCheckpoint(
                step_order=2,
                name="Đường 2",
                expected_outcome=r"$x - y \le 4$.",
            ),
        ],
    )

    status, reasons = check_essay_reference(method, "Giao của hai nửa mặt phẳng.")

    assert (status, reasons) == (VerificationStatus.PASSED, [])


def test_true_false_verifier_checks_viete() -> None:
    result = verify_true_false(
        _blueprint_slot().model_copy(update={"question_type": QuestionKind.TRUE_FALSE}),
        TrueFalseDraft(
            stem="Cho phương trình x^2 - 5x + 6 = 0.",
            statements=[
                TrueFalseStatementDraft(id="a", content="Tổng hai nghiệm bằng 5."),
                TrueFalseStatementDraft(id="b", content="Tích hai nghiệm bằng -6."),
                TrueFalseStatementDraft(id="c", content="Tích hai nghiệm bằng 6."),
            ],
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.PASSED
    assert [statement.is_correct for statement in result.statements] == [
        True,
        False,
        True,
    ]


def test_unchecked_true_false_needs_review() -> None:
    result = accept_true_false_unchecked(
        _blueprint_slot().model_copy(update={"question_type": QuestionKind.TRUE_FALSE}),
        TrueFalseDraft(
            stem="Cho các phát biểu sau.",
            statements=[
                TrueFalseStatementDraft(id="a", content="Mệnh đề a đúng."),
                TrueFalseStatementDraft(id="b", content="Mệnh đề b sai."),
            ],
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert NO_COMPATIBLE_CHECKER in result.reject_reasons
    assert [statement.is_correct for statement in result.statements] == [None, None]


def test_essay_reference_keeps_checkpoints() -> None:
    method = SolutionMethod(
        method_id="M01",
        method_name="Phân tích nhân tử",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Phân tích",
                expected_outcome="(x-2)(x-3)=0",
                relative_weight=1.0,
            )
        ],
    )

    status, reasons = check_essay_reference(method, "x=2 hoặc x=3")

    assert status == VerificationStatus.PASSED
    assert reasons == []
    assert method.checkpoints[0].expected_outcome


def test_essay_reference_without_checkpoints_needs_review() -> None:
    status, reasons = check_essay_reference(
        SolutionMethod(method_id="M01", method_name="Thiếu bước", checkpoints=[]),
        "",
    )

    assert status == VerificationStatus.NEEDS_REVIEW
    assert "missing checkpoints" in reasons
    assert "missing final answer" in reasons


@pytest.mark.asyncio
async def test_pipeline_does_not_retry_checker_misses() -> None:
    """Solver/checker rejects no longer burn regenerate calls — only form gates retry."""
    llm = _FailingLLM()
    settings = Settings(
        _env_file=None,
        assignment_generation_max_retries_per_question=1,
        assignment_generation_concurrency=1,
        assignment_generation_enable_checker=True,
        assignment_generation_enable_llm_verifier=False,
    )
    pipeline = AssignmentGenerationPipeline(
        settings=settings,
        retrieval=_EmptyRetrieval(),
        llm=llm,
        rubric_generator=_UnusedRubric(),  # type: ignore[arg-type]
    )

    result = await pipeline.run(
        _request(
            question_count=1,
            question_distribution={"mcq": 1, "true_false": 0, "essay": 0},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=1,
        )
    )

    assert llm.calls == 1
    assert result.questions[0].verification_status == VerificationStatus.NEEDS_REVIEW


@pytest.mark.asyncio
async def test_pipeline_keeps_mcq_when_essay_prompt_rejected() -> None:
    """invalid_prompt on essay batch must not discard already-built MCQs."""
    choices = [
        McqChoice(label=label, content=content)
        for label, content in zip("ABCD", ["1", "2", "3", "4"], strict=True)
    ]
    llm = _ScriptedLLM(
        [
            McqBatchDraftWithSolution(
                items=[
                    SequencedMcqDraftWithSolution(
                        sequence=1,
                        stem="Tìm giao điểm của hai đường thẳng?",
                        choices=choices,
                        solution="Nghiệm (1;1).",
                        model_answer="A",
                    )
                ]
            ),
            McqReviewFixResult(
                is_correct=True,
                stem="Tìm giao điểm của hai đường thẳng?",
                choices=choices,
                solution="Nghiệm (1;1).",
                model_answer="A",
                valid_choice_labels=["A"],
                notes="ok",
            ),
            PermanentJobError(
                "OpenAI rejected the request (model=gpt-5-mini BadRequestError "
                "status=400 code=invalid_prompt Invalid prompt: usage policy)"
            ),
        ]
    )
    pipeline = AssignmentGenerationPipeline(
        settings=Settings(
            _env_file=None,
            assignment_generation_max_retries_per_question=0,
            assignment_generation_concurrency=1,
            assignment_generation_include_solution=True,
            assignment_generation_enable_checker=False,
            assignment_generation_enable_llm_verifier=True,
        ),
        retrieval=_EmptyRetrieval(),
        llm=llm,
        rubric_generator=_UnusedRubric(),  # type: ignore[arg-type]
    )
    result = await pipeline.run(
        _request(
            question_count=2,
            question_distribution={"mcq": 1, "true_false": 0, "essay": 1},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=2,
        )
    )

    assert len(result.questions) == 2
    mcq = next(q for q in result.questions if q.question_type == QuestionKind.MCQ)
    essay = next(q for q in result.questions if q.question_type == QuestionKind.ESSAY)
    assert mcq.verification_status == VerificationStatus.PASSED
    assert mcq.correct_labels == ["A"]
    assert essay.verification_status == VerificationStatus.NEEDS_REVIEW
    assert OPENAI_PROMPT_REJECTED in essay.reject_reasons


@pytest.mark.asyncio
async def test_checker_off_does_not_retry_form_gate_defects() -> None:
    """Form defects stay NEEDS_REVIEW for teachers; no extra LLM rewrites."""
    sample = "Cho hàm số y=-x^2+6x-5. Hãy cho biết parabol mở lên hay mở xuống?"
    llm = _ScriptedLLM(
        [
            McqBatchDraft(
                items=[
                    SequencedMcqDraft(
                        sequence=1,
                        stem=sample,
                        choices=[
                            McqChoice(label=label, content=content)
                            for label, content in zip(
                                "ABCD",
                                ["Mở lên", "Mở xuống", "Không xác định", "Đường thẳng"],
                                strict=True,
                            )
                        ],
                    )
                ]
            ),
            # Would be used if repair wrongly retried
            McqDraft(
                stem="Chọn mô tả đúng sau khi sửa?",
                choices=[
                    McqChoice(label=label, content=content)
                    for label, content in zip(
                        "ABCD", ["Một", "Hai", "Ba", "Bốn"], strict=True
                    )
                ],
            ),
        ]
    )
    pipeline = AssignmentGenerationPipeline(
        settings=Settings(
            _env_file=None,
            assignment_generation_max_retries_per_question=2,
            assignment_generation_concurrency=1,
            assignment_generation_include_solution=False,
            assignment_generation_enable_checker=False,
            assignment_generation_enable_llm_verifier=False,
        ),
        retrieval=_ChunkRetrieval(
            [_item("c1", "M01", "Parabol", sample, ["nhầm chiều mở"])]
        ),
        llm=llm,
        rubric_generator=_UnusedRubric(),  # type: ignore[arg-type]
    )
    result = await pipeline.run(
        _request(
            question_count=1,
            question_distribution={"mcq": 1, "true_false": 0, "essay": 0},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=1,
        )
    )

    assert llm.calls == 1
    assert result.questions[0].verification_status == VerificationStatus.NEEDS_REVIEW
    assert (
        "stem is too close to a retrieved sample problem"
        in result.questions[0].reject_reasons
    )


@pytest.mark.asyncio
async def test_classification_item_is_not_retried() -> None:
    llm = _ScriptedLLM(
        [
            _solved_draft(
                "Chọn mô tả đúng của phương trình bậc hai?",
                ["Có bậc hai", "Có bậc ba", "Vô nghiệm", "Không có ẩn"],
                model_answer="A",
                solution="Bậc của x là 2.",
            )
        ]
    )
    result = await _run_mcq(llm, retries=2, include_solution=True)
    question = result.questions[0]
    assert isinstance(question, GeneratedMcq)

    assert llm.calls == 1
    assert question.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "no compatible checker" in question.reject_reasons
    assert question.correct_labels == []
    assert question.model_answer == "A"
    assert question.solution == "Bậc của x là 2."


@pytest.mark.asyncio
async def test_pipeline_keeps_checker_miss_without_retry() -> None:
    llm = _ScriptedLLM(
        [
            _solved_draft(
                "Giải phương trình x^2 - 5x + 6 = 0.",
                ["x = 1", "x = 0", "x = 4", "x = 7"],
            ),
            _solved_draft("Xét các biểu thức sau đây.", ["1", "2", "3", "4"]),
        ]
    )
    result = await _run_mcq(llm, retries=1, include_solution=False)
    question = result.questions[0]

    assert llm.calls == 1
    assert isinstance(question, GeneratedMcq)
    assert question.stem.startswith("Giải phương trình")
    assert "no unique choice matches the solved roots" in question.reject_reasons


@pytest.mark.asyncio
async def test_fake_relation_is_retried() -> None:
    llm = _ScriptedLLM(
        [
            _solved_draft(
                "Chọn bất phương trình đúng?",
                ["$x + 1 \\rightarrow 2$", "Ba", "Bốn", "Năm"],
                model_answer="A",
                solution="Dấu nối không phải quan hệ.",
            ),
            _solved_draft(
                "Chọn mô tả đúng?",
                ["Bậc nhất", "Bậc hai", "Bậc ba", "Bậc bốn"],
                model_answer="A",
                solution="Ẩn có bậc nhất.",
            ),
        ]
    )
    result = await _run_mcq(llm, retries=1, include_solution=True)
    question = result.questions[0]
    assert isinstance(question, GeneratedMcq)

    assert llm.calls == 2
    assert question.stem == "Chọn mô tả đúng?"
    assert question.correct_labels == []
    assert (
        "formula uses a non-relation between expressions" not in question.reject_reasons
    )


@pytest.mark.asyncio
async def test_include_solution_off_omits_model_answer_fields() -> None:
    llm = _ScriptedLLM(
        [
            McqDraft(
                stem="Chọn mô tả đúng?",
                choices=[
                    McqChoice(label="A", content="Bậc nhất"),
                    McqChoice(label="B", content="Bậc hai"),
                    McqChoice(label="C", content="Bậc ba"),
                    McqChoice(label="D", content="Bậc bốn"),
                ],
            )
        ]
    )
    await _run_mcq(llm, retries=0, include_solution=False)

    assert llm.calls == 1
    assert llm.response_models == [McqBatchDraft]
    assert "model_answer" not in llm.system_prompts[0]


@pytest.mark.asyncio
async def test_pipeline_does_not_retry_model_answer_disagreement() -> None:
    llm = _ScriptedLLM(
        [
            _solved_draft(
                "Chọn nghiệm của $3x + 5y < 20$?",
                ["$(2, 3)$", "$(1, 5)$", "$(0, 4)$", "$(5, 1)$"],
                model_answer="A",
                solution="Không điểm nào thỏa.",
            ),
            _solved_draft(
                r"Chọn nghiệm của hệ \(\begin{cases} 2x + 3y < 6 \\ x - y \geq 1 \end{cases}\)?",
                [
                    "Hệ có nghiệm là $(2, 0)$.",
                    "Hệ có nghiệm là $(1, 1)$.",
                    "Hệ có nghiệm là $(0, 2)$.",
                    "Hệ có nghiệm là $(0, 0)$.",
                ],
                model_answer="B",
                solution="Thử từng điểm.",
            ),
        ]
    )
    result = await _run_mcq(llm, retries=1, include_solution=True)
    question = result.questions[0]
    assert isinstance(question, GeneratedMcq)

    assert llm.calls == 1
    assert question.verification_status == VerificationStatus.NEEDS_REVIEW
    assert question.reject_reasons


@pytest.mark.asyncio
async def test_later_question_does_not_reuse_chunks_already_taken() -> None:
    retrieval = _ChunkRetrieval(
        [
            _item("c1", "M01", "Delta", "Đề mẫu một", ["sai dấu"]),
            _item("c2", "M02", "Phân tích", "Đề mẫu hai", []),
            _item("c3", "M03", "Đặt ẩn", "Đề mẫu ba", []),
        ]
    )
    llm = _ScriptedLLM(
        [
            McqBatchDraft(
                items=[
                    SequencedMcqDraft(
                        sequence=1,
                        stem="Chọn mô tả đúng của câu một?",
                        choices=[
                            McqChoice(label=label, content=content)
                            for label, content in zip(
                                "ABCD", ["Một", "Hai", "Ba", "Bốn"], strict=True
                            )
                        ],
                    ),
                    SequencedMcqDraft(
                        sequence=2,
                        stem="Chọn mô tả đúng của câu hai?",
                        choices=[
                            McqChoice(label=label, content=content)
                            for label, content in zip(
                                "ABCD", ["Năm", "Sáu", "Bảy", "Tám"], strict=True
                            )
                        ],
                    ),
                ]
            )
        ]
    )
    pipeline = AssignmentGenerationPipeline(
        settings=Settings(
            _env_file=None,
            assignment_generation_max_retries_per_question=0,
            assignment_generation_concurrency=1,
            assignment_generation_include_solution=False,
            assignment_generation_enable_checker=True,
            assignment_generation_enable_llm_verifier=False,
        ),
        retrieval=retrieval,
        llm=llm,
        rubric_generator=_UnusedRubric(),  # type: ignore[arg-type]
    )
    result = await pipeline.run(
        _request(
            question_count=2,
            question_distribution={"mcq": 2, "true_false": 0, "essay": 0},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=2,
        )
    )

    assert llm.calls == 1
    assert result.questions[0].retrieved_chunk_ids == ["c1", "c2", "c3"]
    assert result.questions[1].retrieved_chunk_ids == []


@pytest.mark.asyncio
async def test_two_mcq_slots_use_one_batch_writer_call() -> None:
    llm = _ScriptedLLM(
        [
            McqBatchDraftWithSolution(
                items=[
                    SequencedMcqDraftWithSolution(
                        sequence=1,
                        stem="Chọn mô tả đúng của câu một?",
                        choices=[
                            McqChoice(label=label, content=content)
                            for label, content in zip(
                                "ABCD", ["Một", "Hai", "Ba", "Bốn"], strict=True
                            )
                        ],
                        solution="Một.",
                        model_answer="A",
                    ),
                    SequencedMcqDraftWithSolution(
                        sequence=2,
                        stem="Chọn mô tả đúng của câu hai?",
                        choices=[
                            McqChoice(label=label, content=content)
                            for label, content in zip(
                                "ABCD", ["Năm", "Sáu", "Bảy", "Tám"], strict=True
                            )
                        ],
                        solution="Năm.",
                        model_answer="A",
                    ),
                ]
            )
        ]
    )
    result = await _run_mcq_count(llm, count=2, retries=0, include_solution=True)

    assert llm.calls == 1
    assert llm.response_models[0] is McqBatchDraftWithSolution
    assert len(result.questions) == 2
    assert result.questions[0].stem.endswith("một?")
    assert result.questions[1].stem.endswith("hai?")


@pytest.mark.asyncio
async def test_batch_missing_item_is_repaired_with_single_call() -> None:
    llm = _ScriptedLLM(
        [
            McqBatchDraftWithSolution(
                items=[
                    SequencedMcqDraftWithSolution(
                        sequence=1,
                        stem="Chọn mô tả đúng của câu một?",
                        choices=[
                            McqChoice(label=label, content=content)
                            for label, content in zip(
                                "ABCD", ["Một", "Hai", "Ba", "Bốn"], strict=True
                            )
                        ],
                        solution="Một.",
                        model_answer="A",
                    )
                ]
            ),
            _solved_draft(
                "Chọn mô tả đúng của câu hai?",
                ["Năm", "Sáu", "Bảy", "Tám"],
                model_answer="A",
            ),
        ]
    )
    result = await _run_mcq_count(llm, count=2, retries=0, include_solution=True)

    assert llm.calls == 2
    assert llm.response_models[0] is McqBatchDraftWithSolution
    assert llm.response_models[1] is McqDraftWithSolution
    assert result.questions[1].stem.endswith("hai?")


@pytest.mark.asyncio
async def test_batch_failed_item_is_retried_with_single_call() -> None:
    llm = _ScriptedLLM(
        [
            McqBatchDraftWithSolution(
                items=[
                    SequencedMcqDraftWithSolution(
                        sequence=1,
                        stem="Chọn bất phương trình đúng?",
                        choices=[
                            McqChoice(label="A", content="$x + 1 \\rightarrow 2$"),
                            McqChoice(label="B", content="Ba"),
                            McqChoice(label="C", content="Bốn"),
                            McqChoice(label="D", content="Năm"),
                        ],
                        solution="Dấu nối không phải quan hệ.",
                        model_answer="A",
                    )
                ]
            ),
            _solved_draft(
                "Chọn mô tả đúng?",
                ["Bậc nhất", "Bậc hai", "Bậc ba", "Bậc bốn"],
                model_answer="A",
            ),
        ]
    )
    result = await _run_mcq(llm, retries=1, include_solution=True)
    question = result.questions[0]
    assert isinstance(question, GeneratedMcq)

    assert llm.calls == 2
    assert llm.response_models[0] is McqBatchDraftWithSolution
    assert llm.response_models[1] is McqDraftWithSolution
    assert question.stem == "Chọn mô tả đúng?"


@pytest.mark.asyncio
async def test_essay_batch_uses_one_stem_call_and_per_item_rubric() -> None:
    llm = _ScriptedLLM(
        [
            EssayBatchDraft(
                items=[
                    SequencedEssayDraft(sequence=1, stem="Giải phương trình $x^2=1$."),
                    SequencedEssayDraft(sequence=2, stem="Giải phương trình $x^2=4$."),
                ]
            )
        ]
    )
    rubric = _CountingRubric()
    pipeline = AssignmentGenerationPipeline(
        settings=Settings(
            _env_file=None,
            assignment_generation_max_retries_per_question=0,
            assignment_generation_concurrency=1,
            assignment_generation_include_solution=False,
            assignment_generation_include_rubric=True,
            assignment_generation_enable_checker=True,
            assignment_generation_enable_llm_verifier=False,
        ),
        retrieval=_EmptyRetrieval(),
        llm=llm,
        rubric_generator=rubric,  # type: ignore[arg-type]
    )
    result = await pipeline.run(
        _request(
            question_count=2,
            question_distribution={"mcq": 0, "true_false": 0, "essay": 2},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=2,
        )
    )

    assert llm.calls == 1
    assert llm.response_models[0] is EssayBatchDraft
    assert rubric.calls == 2
    assert len(result.questions) == 2


@pytest.mark.asyncio
async def test_essay_gets_a_final_answer_but_no_rubric_by_default() -> None:
    llm = _ScriptedLLM(
        [
            EssayBatchDraft(
                items=[
                    SequencedEssayDraft(sequence=1, stem="Giải phương trình $x^2=1$.")
                ]
            ),
            EssaySolveResult(final_answer="$x=1$ hoặc $x=-1$"),
            EssayReviewFixResult(is_correct=True, final_answer="$x=1$ hoặc $x=-1$"),
        ]
    )
    pipeline = AssignmentGenerationPipeline(
        settings=Settings(
            _env_file=None,
            assignment_generation_max_retries_per_question=0,
            assignment_generation_enable_checker=False,
            assignment_generation_enable_llm_verifier=True,
        ),
        retrieval=_EmptyRetrieval(),
        llm=llm,
        rubric_generator=_UnusedRubric(),  # type: ignore[arg-type]
    )
    result = await pipeline.run(
        _request(
            question_count=1,
            question_distribution={"mcq": 0, "true_false": 0, "essay": 1},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=1,
        )
    )

    question = result.questions[0]
    assert isinstance(question, GeneratedEssay)
    assert question.verification_status == VerificationStatus.PASSED
    assert question.final_answer == "$x=1$ hoặc $x=-1$"
    assert question.solution_method.checkpoints == []
    assert question.alternative_methods == []


def test_generated_essay_exposes_solution_checkpoints() -> None:
    method = SolutionMethod(
        method_id="M01",
        method_name="Phân tích nhân tử",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Phân tích",
                expected_outcome="(x-2)(x-3)=0",
                relative_weight=1.0,
            )
        ],
    )
    rubric = GeneratedRubricResult(
        question_id="q1",
        raw_problem="Giải phương trình.",
        solution_method=method,
        final_answer="x=2 hoặc x=3",
    )
    generated = verify_essay(
        _blueprint_slot(), "Giải phương trình x^2 - 5x + 6 = 0.", rubric, ["c1"]
    )

    assert generated.solution_method.checkpoints
    assert generated.verification_status == VerificationStatus.PASSED


def _wrap_for_response_model(
    draft: BaseModel, response_model: type[BaseModel]
) -> BaseModel:
    if isinstance(draft, response_model):
        return draft
    if response_model is McqBatchDraftWithSolution and isinstance(
        draft, McqDraftWithSolution
    ):
        return McqBatchDraftWithSolution(
            items=[
                SequencedMcqDraftWithSolution(
                    sequence=1,
                    stem=draft.stem,
                    choices=draft.choices,
                    solution=draft.solution,
                    model_answer=draft.model_answer,
                )
            ]
        )
    if response_model is McqBatchDraft and isinstance(draft, McqDraft):
        return McqBatchDraft(
            items=[
                SequencedMcqDraft(
                    sequence=1,
                    stem=draft.stem,
                    choices=draft.choices,
                )
            ]
        )
    if response_model is EssayBatchDraft and isinstance(draft, EssayDraft):
        return EssayBatchDraft(items=[SequencedEssayDraft(sequence=1, stem=draft.stem)])
    raise AssertionError(
        f"scripted draft type {type(draft).__name__} does not match {response_model.__name__}"
    )


class _FailingLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[BaseModel],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> BaseModel:
        del messages, model, temperature
        self.calls += 1
        draft = McqDraftWithSolution(
            stem="Tính giá trị của biểu thức sau.",
            choices=[
                McqChoice(label="A", content="1"),
                McqChoice(label="B", content="2"),
                McqChoice(label="C", content="3"),
                McqChoice(label="D", content="4"),
            ],
            solution="Chưa đủ dữ kiện.",
            model_answer="A",
        )
        return _wrap_for_response_model(draft, response_model)


class _ScriptedLLM:
    def __init__(self, drafts: list[BaseModel | BaseException]) -> None:
        self._drafts = drafts
        self.calls = 0
        self.response_models: list[type[BaseModel]] = []
        self.system_prompts: list[str] = []

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[BaseModel],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> BaseModel:
        del model, temperature
        self.calls += 1
        self.response_models.append(response_model)
        system = messages[0]["content"]
        assert isinstance(system, str)
        self.system_prompts.append(system)
        draft = self._drafts[min(self.calls, len(self._drafts)) - 1]
        if isinstance(draft, BaseException):
            raise draft
        return _wrap_for_response_model(draft, response_model)


class _ChunkRetrieval:
    def __init__(self, items: list[RetrievalResultItem]) -> None:
        self._items = items

    async def retrieve_reference_rubrics(
        self, **kwargs: object
    ) -> list[RetrievalResultItem]:
        del kwargs
        return list(self._items)


def _solved_draft(
    stem: str,
    contents: list[str],
    *,
    model_answer: str | None = None,
    solution: str | None = None,
) -> McqDraft:
    choices = [
        McqChoice(label=label, content=content)
        for label, content in zip("ABCD", contents, strict=True)
    ]
    if model_answer is None:
        return McqDraft(stem=stem, choices=choices)
    return McqDraftWithSolution(
        stem=stem,
        choices=choices,
        solution=solution or "Lời giải ngắn.",
        model_answer=model_answer,
    )


async def _run_mcq(llm: object, *, retries: int, include_solution: bool):
    return await _run_mcq_count(
        llm, count=1, retries=retries, include_solution=include_solution
    )


async def _run_mcq_count(
    llm: object,
    *,
    count: int,
    retries: int,
    include_solution: bool,
):
    pipeline = AssignmentGenerationPipeline(
        settings=Settings(
            _env_file=None,
            assignment_generation_max_retries_per_question=retries,
            assignment_generation_concurrency=1,
            assignment_generation_include_solution=include_solution,
            assignment_generation_enable_checker=True,
            assignment_generation_enable_llm_verifier=False,
        ),
        retrieval=_EmptyRetrieval(),
        llm=llm,  # type: ignore[arg-type]
        rubric_generator=_UnusedRubric(),  # type: ignore[arg-type]
    )
    return await pipeline.run(
        _request(
            question_count=count,
            question_distribution={"mcq": count, "true_false": 0, "essay": 0},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=float(count),
        )
    )


class _EmptyRetrieval:
    async def retrieve_reference_rubrics(
        self, **kwargs: object
    ) -> list[RetrievalResultItem]:
        del kwargs
        return []


class _UnusedRubric:
    async def generate_rubric_for_question(
        self, **kwargs: object
    ) -> GeneratedRubricResult:
        del kwargs
        raise AssertionError("essay rubric should not run for an MCQ slot")


class _CountingRubric:
    def __init__(self) -> None:
        self.calls = 0

    async def generate_rubric_for_question(
        self, **kwargs: object
    ) -> GeneratedRubricResult:
        self.calls += 1
        raw_problem = str(kwargs.get("raw_problem") or "")
        question_id = str(kwargs.get("question_id") or f"q{self.calls}")
        method = SolutionMethod(
            method_id="M01",
            method_name="Phương pháp chuẩn",
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1,
                    name="Bước 1",
                    expected_outcome="Hoàn thành bước chính",
                    relative_weight=1.0,
                )
            ],
        )
        return GeneratedRubricResult(
            question_id=question_id,
            raw_problem=raw_problem,
            solution_method=method,
            final_answer="Đáp án mẫu",
        )


def _item(
    chunk_id: str,
    method_id: str,
    method_name: str,
    raw_problem: str,
    pitfalls: list[str],
    *,
    doc_id: str = "doc-1",
    score: float = 0.9,
    topic: str = "quadratic_equation",
    sub_topic: str | None = None,
) -> RetrievalResultItem:
    return RetrievalResultItem(
        chunk_id=chunk_id,
        doc_id=doc_id,
        chunk_type="CHILD_METHOD",
        final_score=score,
        vector_score=0.8,
        lexical_score=0.7,
        metadata_score=0.6,
        raw_content=method_name,
        payload=ChunkPayload(
            doc_id=doc_id,
            chunk_type="CHILD_METHOD",
            subject="Toán",
            grade=10,
            topic=topic,
            sub_topic=sub_topic,
            method_id=method_id,
            method_name=method_name,
            core_concept=method_name,
            final_answer="x=2 hoặc x=3",
            raw_problem=raw_problem,
            common_pitfalls=pitfalls,
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1,
                    name="Đối chiếu",
                    expected_outcome="OUTCOME 2x + 3y > 6",
                )
            ],
        ),
    )
