from typing import Any
from uuid import uuid4

import pytest
from app.core.exceptions import RetryableJobError
from app.schemas.learning_paths import (
    LearningPathContentRequest,
    LearningPathFlashcard,
    LearningPathKnowledge,
    LearningPathSessionInput,
    LearningPathSessionText,
    LearningPathStageInput,
    RationaleDraft,
    StageDraft,
    StageStrategy,
)
from app.services.learning_path_content import (
    generate_learning_path_content,
    normalize_stage,
)
from fastapi.testclient import TestClient

K1 = uuid4()
K2 = uuid4()


def _stage(key: str = "s1", count: int = 2) -> LearningPathStageInput:
    return LearningPathStageInput(
        stage_key=key,
        lesson_name="Phương trình bậc hai",
        strategy=StageStrategy.REMEDIATE,
        flashcard_count=count,
        knowledge=[
            LearningPathKnowledge(
                node_id=K1, name="Công thức nghiệm", requirement="Giải bằng Δ"
            ),
            LearningPathKnowledge(node_id=K2, name="Vi-ét", requirement=None),
        ],
    )


def _session(key: str = "x1", stage_key: str = "s1") -> LearningPathSessionInput:
    return LearningPathSessionInput(
        session_key=key,
        stage_key=stage_key,
        order_index=1,
        activity_kinds=["FLASHCARD"],
    )


def _card(node, front: str = "Δ là gì?") -> LearningPathFlashcard:
    return LearningPathFlashcard(
        knowledge_node_id=node, front=front, back="Δ = b² − 4ac"
    )


def test_normalize_drops_unknown_nodes_duplicates_and_sessions_and_caps_count():
    draft = StageDraft(
        flashcards=[
            _card(K1),
            _card(K1, front="  Δ là gì? "),
            _card(uuid4(), front="Bịa"),
            _card(K2, front="Tổng hai nghiệm?"),
            _card(K1, front="Thẻ thừa"),
        ],
        sessions=[
            LearningPathSessionText(session_key="x1", title="  Nhiệm vụ 1 ", goal=None),
            LearningPathSessionText(session_key="lạ", title="Không được dùng"),
        ],
    )

    content, texts = normalize_stage(_stage(count=2), [_session()], draft)

    assert [c.front for c in content.flashcards] == ["Δ là gì?", "Tổng hai nghiệm?"]
    assert [t.session_key for t in texts] == ["x1"]
    assert texts[0].title == "Nhiệm vụ 1"


class FakeLLM:
    def __init__(self, fail_stages: bool = False) -> None:
        self.fail_stages = fail_stages
        self.calls: list[str] = []

    async def create_structured_completion(
        self,
        messages: list[dict[str, Any]],
        response_model: type,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> Any:
        self.calls.append(response_model.__name__)
        if response_model is RationaleDraft:
            return RationaleDraft(
                rationale="Bài 1 cần lấp lỗ hổng nên có nhiều buổi hơn."
            )
        if self.fail_stages:
            raise RetryableJobError("timeout")
        return StageDraft(flashcards=[_card(K1)], sessions=[])


async def test_generate_skips_final_test_and_returns_partial_results():
    request = LearningPathContentRequest(
        subject="Toán",
        grade_level="10",
        stages=[
            _stage("s1"),
            LearningPathStageInput(
                stage_key="final",
                lesson_name="Tổng kết",
                strategy=StageStrategy.FINAL_TEST,
            ),
        ],
        sessions=[_session()],
    )
    llm = FakeLLM()

    result = await generate_learning_path_content(request, llm)

    assert [s.stage_key for s in result.stages] == ["s1"]
    assert result.rationale
    assert llm.calls.count("StageDraft") == 1


async def test_generate_keeps_rationale_when_stages_fail_and_raises_when_all_fail():
    request = LearningPathContentRequest(subject="Toán", stages=[_stage()], sessions=[])

    result = await generate_learning_path_content(request, FakeLLM(fail_stages=True))
    assert result.stages == []
    assert result.rationale

    class AllFail(FakeLLM):
        async def create_structured_completion(self, *args: Any, **kwargs: Any) -> Any:
            raise RetryableJobError("down")

    with pytest.raises(Exception, match="every stage"):
        await generate_learning_path_content(request, AllFail())


def test_http_contract_is_camel_case(monkeypatch):
    from app.api.v1 import learning_paths as route
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(route.router, prefix="/api/v1/learning-paths")

    async def fake_generate(request, client):
        assert request.stages[0].flashcard_count == 2
        return await generate_learning_path_content(request, FakeLLM())

    monkeypatch.setattr(route, "generate_learning_path_content", fake_generate)
    body = {
        "subject": "Toán",
        "gradeLevel": "10",
        "learnerTier": "WEAK",
        "goal": "AUTO",
        "stages": [
            {
                "stageKey": "s1",
                "lessonName": "Phương trình bậc hai",
                "strategy": "REMEDIATE",
                "flashcardCount": 2,
                "knowledge": [{"nodeId": str(K1), "name": "Công thức nghiệm"}],
            }
        ],
        "sessions": [
            {
                "sessionKey": "x1",
                "stageKey": "s1",
                "orderIndex": 1,
                "activityKinds": ["QUIZ"],
            }
        ],
    }

    response = TestClient(app).post("/api/v1/learning-paths/content", json=body)

    assert response.status_code == 200
    data = response.json()
    assert data["stages"][0]["flashcards"][0]["knowledgeNodeId"] == str(K1)
    assert "commonMistake" in data["stages"][0]["flashcards"][0]
