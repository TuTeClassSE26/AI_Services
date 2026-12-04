from typing import Any
from uuid import uuid4

import pytest
from app.core.exceptions import RetryableJobError
from app.schemas.assignment_generation import (
    AssignmentGenerationResult,
    Difficulty,
    GeneratedMcq,
    McqChoice,
    TeacherRequest,
    VerificationStatus,
)
from app.schemas.learning_paths import (
    CognitiveLevelName,
    HintBatchDraft,
    HintItem,
    HintQuestion,
    LearningPathHintRequest,
    LearningPathQuestionRequest,
    QuestionSlot,
    QuestionTarget,
)
from app.services.learning_path_extras import (
    accept_question,
    build_teacher_request,
    generate_hints,
    generate_questions,
    normalize_hints,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient

K1 = uuid4()
K2 = uuid4()


def _hint_question(key: str = "q1") -> HintQuestion:
    return HintQuestion(
        question_key=key,
        content="Nghiệm của x² − 5x + 6 = 0 là?",
        options=["x = 2; x = 3", "x = 1; x = 6"],
        correct_options=["x = 2; x = 3"],
        hint_count=2,
    )


def test_normalize_hints_drops_answer_leaks_duplicates_and_caps():
    hints = normalize_hints(
        _hint_question(),
        [
            "Em nhớ lại công thức Δ.",
            "Đáp án là X = 2; x = 3 nhé",
            "  em nhớ lại   công thức Δ. ",
            "",
            "Tính Δ = b² − 4ac.",
            "Gợi ý thừa",
        ],
    )

    assert hints == ["Em nhớ lại công thức Δ.", "Tính Δ = b² − 4ac."]


class HintLLM:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.batches = 0

    async def create_structured_completion(
        self, messages, response_model, model=None, temperature=0.0
    ):
        self.batches += 1
        if self.fail:
            raise RetryableJobError("down")
        return HintBatchDraft(
            items=[
                HintItem(question_key="q1", hints=["Nhớ lại Δ."]),
                HintItem(question_key="lạ", hints=["Không được dùng"]),
            ]
        )


async def test_generate_hints_batches_and_filters_unknown_keys():
    request = LearningPathHintRequest(
        subject="Toán", questions=[_hint_question(f"q{i}") for i in range(1, 13)]
    )
    llm = HintLLM()

    result = await generate_hints(request, llm)

    assert llm.batches == 2
    assert {i.question_key for i in result.items} == {"q1"}


async def test_generate_hints_raises_when_every_batch_fails():
    request = LearningPathHintRequest(subject="Toán", questions=[_hint_question()])
    with pytest.raises(Exception, match="every batch"):
        await generate_hints(request, HintLLM(fail=True))


def _slot(level=CognitiveLevelName.APPLY) -> QuestionSlot:
    return QuestionSlot(
        slot_key="a:Apply",
        lesson_name="Phương trình bậc hai",
        level=level,
        targets=[
            QuestionTarget(knowledge_node_id=K1, knowledge_name="Công thức nghiệm"),
            QuestionTarget(knowledge_node_id=K2, knowledge_name="Vi-ét"),
            QuestionTarget(knowledge_node_id=K1, knowledge_name="Công thức nghiệm"),
        ],
    )


def test_build_teacher_request_is_mcq_only_with_one_difficulty_in_target_order():
    request = build_teacher_request("Toán", 10, _slot())

    assert request.question_count == 3
    assert request.question_distribution.mcq == 3
    assert request.difficulty_distribution.hard == 1.0
    assert request.topics == ["Công thức nghiệm", "Vi-ét"]
    assert [p.topic for p in request.question_plan or []] == [
        "Công thức nghiệm",
        "Vi-ét",
        "Công thức nghiệm",
    ]



def test_build_teacher_request_asks_the_writer_for_van_dung_cao_on_challenge_slots():
    request = build_teacher_request("Toán", 9, _slot(CognitiveLevelName.APPLY_HIGH))

    # The distribution only knows easy/medium/hard; the plan carries the real level to the writer.
    assert request.difficulty_distribution.hard == 1.0
    assert {p.difficulty for p in request.question_plan or []} == {Difficulty.VERY_HARD}
    assert Difficulty.VERY_HARD.level_label().startswith("Vận dụng cao")


def _mcq(
    sequence: int, status=VerificationStatus.PASSED, correct=("B",)
) -> GeneratedMcq:
    return GeneratedMcq(
        sequence=sequence,
        stem=f"Câu {sequence}",
        difficulty=Difficulty.HARD,
        score=1,
        verification_status=status,
        choices=[McqChoice(label="A", content="1"), McqChoice(label="B", content="2")],
        correct_labels=list(correct),
        solution="Giải",
    )


def test_accept_question_requires_passed_valid_key_and_maps_target():
    targets = _slot().targets

    ok = accept_question(_mcq(2), targets)
    assert ok is not None and ok.knowledge_node_id == K2 and ok.correct_labels == ["B"]

    assert (
        accept_question(_mcq(1, status=VerificationStatus.NEEDS_REVIEW), targets)
        is None
    )
    assert accept_question(_mcq(1, correct=("C",)), targets) is None
    assert accept_question(_mcq(9), targets) is None


class FakePipeline:
    def __init__(self, fail_slots: set[str] | None = None) -> None:
        self.fail_slots = fail_slots or set()
        self.requests: list[TeacherRequest] = []

    async def run(self, request: TeacherRequest) -> AssignmentGenerationResult:
        self.requests.append(request)
        if request.chapter in self.fail_slots:
            raise RuntimeError("pipeline down")
        return AssignmentGenerationResult(
            questions=[
                _mcq(1),
                _mcq(2, status=VerificationStatus.NEEDS_REVIEW),
                _mcq(3),
            ]
        )


async def test_generate_questions_keeps_only_verified_and_isolates_failed_slots():
    good = _slot()
    bad = _slot().model_copy(update={"slot_key": "b:Apply", "chapter_name": "hỏng"})
    request = LearningPathQuestionRequest(subject="Toán", grade=10, slots=[good, bad])

    result = await generate_questions(request, FakePipeline(fail_slots={"hỏng"}))

    assert [s.slot_key for s in result.slots] == ["a:Apply"]
    assert [q.stem for q in result.slots[0].questions] == ["Câu 1", "Câu 3"]


async def test_generate_questions_raises_when_every_slot_fails():
    bad = _slot().model_copy(update={"chapter_name": "hỏng"})
    request = LearningPathQuestionRequest(subject="Toán", grade=10, slots=[bad])
    with pytest.raises(Exception, match="every slot"):
        await generate_questions(request, FakePipeline(fail_slots={"hỏng"}))


def test_http_routes_use_camel_case(monkeypatch):
    from app.api.v1 import learning_paths as route

    monkeypatch.setattr(route, "build_question_pipeline", lambda: FakePipeline())

    async def fake_hints(request: Any, client: Any):
        return await generate_hints(request, HintLLM())

    monkeypatch.setattr(route, "generate_hints", fake_hints)
    app = FastAPI()
    app.include_router(route.router, prefix="/api/v1/learning-paths")
    client = TestClient(app)

    hints = client.post(
        "/api/v1/learning-paths/hints",
        json={
            "subject": "Toán",
            "questions": [
                {
                    "questionKey": "q1",
                    "content": "?",
                    "correctOptions": ["x = 2"],
                    "hintCount": 1,
                }
            ],
        },
    )
    assert hints.status_code == 200
    assert hints.json()["items"][0]["questionKey"] == "q1"

    questions = client.post(
        "/api/v1/learning-paths/questions",
        json={
            "subject": "Toán",
            "grade": 10,
            "slots": [
                {
                    "slotKey": "a:Apply",
                    "lessonName": "PT bậc hai",
                    "level": "Apply",
                    "targets": [{"knowledgeNodeId": str(K1), "knowledgeName": "Δ"}],
                }
            ],
        },
    )
    assert questions.status_code == 200
    body = questions.json()["slots"][0]["questions"][0]
    assert body["knowledgeNodeId"] == str(K1)
    assert body["correctLabels"] == ["B"]
