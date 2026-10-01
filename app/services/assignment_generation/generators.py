"""Question generators for Vietnamese high-school math."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel

from app.schemas.assignment_generation import (
    EssayDraft,
    McqDraft,
    McqDraftWithSolution,
    QuestionBlueprint,
    QuestionKind,
    TrueFalseDraft,
    TrueFalseDraftWithSolution,
)
from app.services.assignment_generation.context_builder import GenerationContext


class StructuredLLM(Protocol):
    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[BaseModel],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> BaseModel: ...


_SHARED_RULES = """Do not copy a sample problem. Change the numbers and the reasoning structure.
Use LaTeX between $ signs for formulas.
The stem must ask the student to do something.
"""

_MCQ_SYSTEM = f"""You write one Vietnamese high-school math multiple-choice item.
Return a stem and exactly four choices labeled A, B, C, and D.
Do not mark which choice is correct. Do not add an explanation or answer key.
{_SHARED_RULES}"""

_MCQ_SYSTEM_WITH_SOLUTION = f"""You write one Vietnamese high-school math multiple-choice item.
Return a stem and exactly four choices labeled A, B, C, and D.
Also return a short solution and model_answer, the single label you believe is correct.
model_answer is not a verified key.
{_SHARED_RULES}"""

_TRUE_FALSE_SYSTEM = f"""You write one Vietnamese high-school true/false item with several statements.
Return a stem and the statements. Do not say whether each statement is true or false.
{_SHARED_RULES}"""

_TRUE_FALSE_SYSTEM_WITH_SOLUTION = f"""You write one Vietnamese high-school true/false item with several statements.
Return a stem, the statements, a short solution, and model_is_correct on each statement.
Those verdicts are not a verified key.
{_SHARED_RULES}"""

_ESSAY_SYSTEM = f"""You write one Vietnamese high-school essay math problem.
Return only the problem stem. Do not include a solution, final answer, or rubric.
{_SHARED_RULES}"""


async def generate_mcq_draft(
    llm: StructuredLLM,
    blueprint: QuestionBlueprint,
    context: GenerationContext,
    *,
    include_solution: bool,
) -> McqDraft:
    response_model = McqDraftWithSolution if include_solution else McqDraft
    system_prompt = _MCQ_SYSTEM_WITH_SOLUTION if include_solution else _MCQ_SYSTEM
    parsed = await llm.create_structured_completion(
        messages=_messages(system_prompt, blueprint, context),
        response_model=response_model,
        temperature=0.7,
    )
    if not isinstance(parsed, McqDraft):
        raise TypeError("MCQ generator returned an unexpected payload")
    return parsed


async def generate_true_false_draft(
    llm: StructuredLLM,
    blueprint: QuestionBlueprint,
    context: GenerationContext,
    *,
    include_solution: bool,
) -> TrueFalseDraft | TrueFalseDraftWithSolution:
    response_model = TrueFalseDraftWithSolution if include_solution else TrueFalseDraft
    system_prompt = _TRUE_FALSE_SYSTEM_WITH_SOLUTION if include_solution else _TRUE_FALSE_SYSTEM
    parsed = await llm.create_structured_completion(
        messages=_messages(system_prompt, blueprint, context),
        response_model=response_model,
        temperature=0.7,
    )
    if not isinstance(parsed, response_model):
        raise TypeError("True/false generator returned an unexpected payload")
    return parsed


async def generate_essay_stem(
    llm: StructuredLLM,
    blueprint: QuestionBlueprint,
    context: GenerationContext,
) -> EssayDraft:
    parsed = await llm.create_structured_completion(
        messages=_messages(_ESSAY_SYSTEM, blueprint, context),
        response_model=EssayDraft,
        temperature=0.7,
    )
    if not isinstance(parsed, EssayDraft):
        raise TypeError("Essay generator returned an unexpected payload")
    return parsed


def _messages(
    system_prompt: str,
    blueprint: QuestionBlueprint,
    context: GenerationContext,
) -> list[dict[str, object]]:
    kind = {
        QuestionKind.MCQ: "trắc nghiệm",
        QuestionKind.TRUE_FALSE: "đúng/sai nhiều mệnh đề",
        QuestionKind.ESSAY: "tự luận",
    }[blueprint.question_type]
    user = (
        f"Loại câu: {kind}\n"
        f"Chủ đề: {blueprint.topic}\n"
        f"Độ khó: {blueprint.difficulty.value}\n"
        f"Điểm: {blueprint.score}\n"
        "Kiến thức tham khảo (không được chép đề mẫu):\n"
        f"{context.prompt_text or 'Không có mục tri thức phù hợp.'}\n"
        "Lỗi thường gặp chỉ dùng để tạo lựa chọn sai. "
        "Đề vẫn yêu cầu giải hoặc mô tả miền nghiệm.\n"
        "Với câu tự luận, nêu đường biên, phía của miền, và có lấy đường biên hay không. "
        "Không yêu cầu vẽ hình hay giao diện."
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user},
    ]
