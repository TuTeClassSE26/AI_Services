"""Question generators for Vietnamese high-school math."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel

from app.schemas.assignment_generation import (
    EssayBatchDraft,
    EssayDraft,
    McqBatchDraft,
    McqBatchDraftWithSolution,
    McqDraft,
    McqDraftWithSolution,
    QuestionBlueprint,
    QuestionKind,
    SequencedMcqDraft,
    SequencedMcqDraftWithSolution,
    SequencedTrueFalseDraft,
    SequencedTrueFalseDraftWithSolution,
    TrueFalseBatchDraft,
    TrueFalseBatchDraftWithSolution,
    TrueFalseDraft,
    TrueFalseDraftWithSolution,
    VisualRole,
)
from app.services.assignment_generation.context_builder import GenerationContext

_SEQUENCE_PREFIX = re.compile(r"(?i)^\s*sequence\s*\d+\s*:\s*")


def strip_sequence_prefix(stem: str) -> str:
    """Drop an internal slot label the writer copied onto the student stem."""
    return _SEQUENCE_PREFIX.sub("", stem, count=1).strip()


@dataclass(frozen=True, slots=True)
class RetryConstraints:
    """Keep a repaired item on its slot pattern instead of collapsing to the first item."""

    locked_concept: str = ""
    locked_fingerprint: str = ""
    avoid_patterns: tuple[str, ...] = ()
    prior_reject_reasons: tuple[str, ...] = ()


class StructuredLLM(Protocol):
    """Protocol for model calls returning structured responses."""

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[BaseModel],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> BaseModel:
        """Request a completion parsed into the specified response model."""
        ...


_SHARED_RULES = """Do not copy a sample problem. Change the numbers and the reasoning structure.
Use LaTeX between $ signs for formulas.
The stem must ask the student to do something.
Follow curriculum/reference notation when given. For Vietnamese parabola form
$y^2=2px$, focus is $(p/2,0)$ and directrix is $x=-p/2$ (not the $y^2=4ax$ form).
"""

_BATCH_DIVERSITY = """Each item must use different numbers and a different problem type / reasoning structure
(not only swapped coefficients). Do not write two items that are the same survey pattern
(e.g. two nearly identical parabola max/min problems). Prefer spreading across the Concept hints below.
Match each item's sequence to the slot list. Return exactly one item per requested sequence.
Put the sequence only in the sequence field. Do not write the word sequence or the slot number at the start of the stem.
"""

_MCQ_SYSTEM = f"""You write one Vietnamese high-school math multiple-choice item.
Return a stem and exactly four choices labeled A, B, C, and D.
Do not mark which choice is correct. Do not add an explanation or answer key.
{_SHARED_RULES}"""

_MCQ_KEY_IN_CHOICES = """After you compute the result, exactly one of A–D must equal that result.
model_answer must be that single label (A/B/C/D). Do not use None/NONE/null.
Do not invent a solution whose answer is missing from the four choices.
Never pick the "nearest" wrong option. If the true answer is not among A–D, change
the choices so the correct result appears, then set model_answer to that label.
Exactly one choice must be mathematically valid for the stem.
"""

_MCQ_SYSTEM_WITH_SOLUTION = f"""You write one Vietnamese high-school math multiple-choice item.
Return a stem and exactly four choices labeled A, B, C, and D.
Also return a short solution and model_answer, the single label you believe is correct.
model_answer is not a verified key.
{_MCQ_KEY_IN_CHOICES}{_SHARED_RULES}"""

_MCQ_BATCH_SYSTEM = f"""You write several Vietnamese high-school math multiple-choice items.
For each item return a stem and exactly four choices labeled A, B, C, and D.
Do not mark which choice is correct. Do not add an explanation or answer key.
{_SHARED_RULES}
{_BATCH_DIVERSITY}"""

_MCQ_BATCH_SYSTEM_WITH_SOLUTION = f"""You write several Vietnamese high-school math multiple-choice items.
For each item return a stem, exactly four choices labeled A, B, C, and D, a short solution, and model_answer.
model_answer is not a verified key.
{_MCQ_KEY_IN_CHOICES}{_SHARED_RULES}
{_BATCH_DIVERSITY}"""

_TRUE_FALSE_SHAPE = """Default to exactly four statements labeled a, b, c, and d.
Include both true and false statements.
A later statement may use a quantity or symbol introduced by an earlier statement.
Each statement must be one complete sentence.
"""

_TRUE_FALSE_SYSTEM = f"""You write one Vietnamese high-school true/false item.
{_TRUE_FALSE_SHAPE}Return a stem and the statements. Do not say whether each statement is true or false.
{_SHARED_RULES}"""

_TRUE_FALSE_SYSTEM_WITH_SOLUTION = f"""You write one Vietnamese high-school true/false item.
{_TRUE_FALSE_SHAPE}Return a stem, the statements, a short solution, and model_is_correct on each statement.
Those verdicts are not a verified key.
{_SHARED_RULES}"""

_TRUE_FALSE_BATCH_SYSTEM = f"""You write several Vietnamese high-school true/false items.
{_TRUE_FALSE_SHAPE}For each item return a stem and the statements. Do not say whether each statement is true or false.
{_SHARED_RULES}
{_BATCH_DIVERSITY}"""

_TRUE_FALSE_BATCH_SYSTEM_WITH_SOLUTION = f"""You write several Vietnamese high-school true/false items.
{_TRUE_FALSE_SHAPE}For each item return a stem, the statements, a short solution, and model_is_correct on each statement.
Those verdicts are not a verified key.
{_SHARED_RULES}
{_BATCH_DIVERSITY}"""

_ESSAY_SYSTEM = f"""You write one Vietnamese high-school essay math problem.
Return only the problem stem. Do not include a solution, final answer, or rubric.
{_SHARED_RULES}"""

_ESSAY_BATCH_SYSTEM = f"""You write several Vietnamese high-school essay math problems.
For each item return only the problem stem. Do not include a solution, final answer, or rubric.
{_SHARED_RULES}
{_BATCH_DIVERSITY}"""

_REGION_HINT = (
    "Lỗi thường gặp chỉ dùng để tạo lựa chọn sai. "
    "Đề vẫn yêu cầu giải hoặc mô tả miền nghiệm.\n"
    "Với câu tự luận, nêu đường biên, phía của miền, và có lấy đường biên hay không. "
    "Không yêu cầu vẽ hình hay giao diện."
)


async def generate_mcq_draft(
    llm: StructuredLLM,
    blueprint: QuestionBlueprint,
    context: GenerationContext,
    *,
    include_solution: bool,
    constraints: RetryConstraints | None = None,
) -> McqDraft:
    """Generate mcq draft."""
    response_model = McqDraftWithSolution if include_solution else McqDraft
    system_prompt = _MCQ_SYSTEM_WITH_SOLUTION if include_solution else _MCQ_SYSTEM
    parsed = await llm.create_structured_completion(
        messages=_messages(system_prompt, blueprint, context, constraints=constraints),
        response_model=response_model,
        temperature=0.7,
    )
    if not isinstance(parsed, McqDraft):
        raise TypeError("MCQ generator returned an unexpected payload")
    return parsed


async def generate_mcq_batch(
    llm: StructuredLLM,
    blueprints: list[QuestionBlueprint],
    contexts: dict[int, GenerationContext],
    *,
    include_solution: bool,
) -> dict[int, McqDraft]:
    """Generate mcq batch."""
    if not blueprints:
        return {}
    response_model = McqBatchDraftWithSolution if include_solution else McqBatchDraft
    system_prompt = (
        _MCQ_BATCH_SYSTEM_WITH_SOLUTION if include_solution else _MCQ_BATCH_SYSTEM
    )
    parsed = await llm.create_structured_completion(
        messages=_batch_messages(system_prompt, blueprints, contexts),
        response_model=response_model,
        temperature=0.7,
    )
    if not isinstance(parsed, (McqBatchDraft, McqBatchDraftWithSolution)):
        raise TypeError("MCQ batch generator returned an unexpected payload")
    return _index_mcq_batch(parsed, include_solution=include_solution)


async def generate_true_false_draft(
    llm: StructuredLLM,
    blueprint: QuestionBlueprint,
    context: GenerationContext,
    *,
    include_solution: bool,
    constraints: RetryConstraints | None = None,
) -> TrueFalseDraft | TrueFalseDraftWithSolution:
    """Generate true false draft."""
    response_model = TrueFalseDraftWithSolution if include_solution else TrueFalseDraft
    system_prompt = (
        _TRUE_FALSE_SYSTEM_WITH_SOLUTION if include_solution else _TRUE_FALSE_SYSTEM
    )
    parsed = await llm.create_structured_completion(
        messages=_messages(system_prompt, blueprint, context, constraints=constraints),
        response_model=response_model,
        temperature=0.7,
    )
    if not isinstance(parsed, response_model):
        raise TypeError("True/false generator returned an unexpected payload")
    return parsed


async def generate_true_false_batch(
    llm: StructuredLLM,
    blueprints: list[QuestionBlueprint],
    contexts: dict[int, GenerationContext],
    *,
    include_solution: bool,
) -> dict[int, TrueFalseDraft | TrueFalseDraftWithSolution]:
    """Generate true false batch."""
    if not blueprints:
        return {}
    response_model = (
        TrueFalseBatchDraftWithSolution if include_solution else TrueFalseBatchDraft
    )
    system_prompt = (
        _TRUE_FALSE_BATCH_SYSTEM_WITH_SOLUTION
        if include_solution
        else _TRUE_FALSE_BATCH_SYSTEM
    )
    parsed = await llm.create_structured_completion(
        messages=_batch_messages(system_prompt, blueprints, contexts),
        response_model=response_model,
        temperature=0.7,
    )
    if not isinstance(parsed, (TrueFalseBatchDraft, TrueFalseBatchDraftWithSolution)):
        raise TypeError("True/false batch generator returned an unexpected payload")
    return _index_true_false_batch(parsed, include_solution=include_solution)


async def generate_essay_stem(
    llm: StructuredLLM,
    blueprint: QuestionBlueprint,
    context: GenerationContext,
    *,
    constraints: RetryConstraints | None = None,
) -> EssayDraft:
    """Generate essay stem."""
    parsed = await llm.create_structured_completion(
        messages=_messages(_ESSAY_SYSTEM, blueprint, context, constraints=constraints),
        response_model=EssayDraft,
        temperature=0.7,
    )
    if not isinstance(parsed, EssayDraft):
        raise TypeError("Essay generator returned an unexpected payload")
    return parsed


async def generate_essay_stem_batch(
    llm: StructuredLLM,
    blueprints: list[QuestionBlueprint],
    contexts: dict[int, GenerationContext],
) -> dict[int, EssayDraft]:
    """Generate essay stem batch."""
    if not blueprints:
        return {}
    parsed = await llm.create_structured_completion(
        messages=_batch_messages(_ESSAY_BATCH_SYSTEM, blueprints, contexts),
        response_model=EssayBatchDraft,
        temperature=0.7,
    )
    if not isinstance(parsed, EssayBatchDraft):
        raise TypeError("Essay batch generator returned an unexpected payload")
    by_sequence: dict[int, EssayDraft] = {}
    for item in parsed.items:
        by_sequence[item.sequence] = EssayDraft(stem=item.stem)
    return by_sequence


def _messages(
    system_prompt: str,
    blueprint: QuestionBlueprint,
    context: GenerationContext,
    *,
    constraints: RetryConstraints | None = None,
) -> list[dict[str, object]]:
    kind = {
        QuestionKind.MCQ: "trắc nghiệm",
        QuestionKind.TRUE_FALSE: "đúng/sai nhiều mệnh đề",
        QuestionKind.ESSAY: "tự luận",
    }[blueprint.question_type]
    user = (
        f"Loại câu: {kind}\n"
        f"Chủ đề: {blueprint.topic}\n"
        f"Mức độ: {blueprint.difficulty.level_label()}\n"
        f"Điểm: {blueprint.score}\n"
        "Kiến thức tham khảo (không được chép đề mẫu):\n"
        f"{context.prompt_text or 'Không có mục tri thức phù hợp.'}\n"
        f"{_constraint_block(constraints)}"
        f"{_figure_block(blueprint)}"
        f"{_REGION_HINT}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user},
    ]


def _figure_block(blueprint: QuestionBlueprint) -> str:
    if not blueprint.figure_source:
        return ""
    if blueprint.visual_role == VisualRole.SCAFFOLD:
        from app.services.assignment_generation.figure_first import (
            ILLUSTRATION_RULES,
            SCAFFOLD_RULES,
            figure_measurements,
            is_plane_construction,
        )

        if not is_plane_construction(blueprint.figure_source):
            return f"Dữ kiện của hình minh họa: {blueprint.figure_source}\n{ILLUSTRATION_RULES}"

        measurements = figure_measurements(blueprint.figure_source)
        return (
            f"Cấu hình hình vẽ (các câu dựng): {blueprint.figure_source}\n"
            f"{SCAFFOLD_RULES}"
            + (
                f"- Số đo chính xác của hình (để tính đúng đáp án ý c): {measurements}\n"
                if measurements
                else ""
            )
        )
    geometry = ""
    if blueprint.visual_family in ("plane_geometry", "general_triangle"):
        from app.services.assignment_generation.figure_first import figure_measurements

        measurements = figure_measurements(blueprint.figure_source)
        geometry = (
            "- Đây là hình học phẳng: đề có thể nêu quan hệ bằng lời (tiếp tuyến, vuông góc, "
            "nội tiếp, trung điểm...) nhưng mọi số đo phải để học sinh đọc trên hình, ví dụ "
            "'Cho hình vẽ bên (độ dài tính theo cm)'.\n"
        )
        if measurements:
            geometry += (
                "- Số đo chính xác của hình (chỉ để bạn tính đáp án; không chép vào đề, phương án "
                f"hay lời giải nếu không suy ra được từ hình): {measurements}\n"
            )
    return (
        "Câu này đi kèm một hình vẽ. Học sinh chỉ nhìn thấy hình, không thấy đoạn dữ kiện sau:\n"
        f"Dữ kiện của hình: {blueprint.figure_source}\n"
        f"{geometry}"
        "- Đề bài phải yêu cầu học sinh đọc dữ kiện từ hình, ví dụ "
        "'Cho hàm số y = f(x) có bảng biến thiên như hình bên' hoặc 'Quan sát hình vẽ bên'.\n"
        "- Không chép công thức, hệ số, tọa độ, độ dài, khoảng hay bất phương trình của hình "
        "vào đề bài, các phương án, các mệnh đề hay lời giải.\n"
        "- Lời giải viết theo cách đọc từ hình, ví dụ 'Từ đồ thị, parabol mở lên và có đỉnh "
        "tại x = 3', không viết lại công thức của hình.\n"
        "- Lời giải và đáp án phải đúng theo dữ kiện của hình.\n"
    )


def _constraint_block(constraints: RetryConstraints | None) -> str:
    if constraints is None:
        return ""
    lines = [
        "Ràng buộc khi viết lại (bắt buộc tuân thủ):",
        "- Giữ đúng dạng bài đã khóa cho slot này; không đổi sang dạng của câu khác trong đề.",
        "- Chỉ đổi số liệu / diễn đạt trong cùng method/concept.",
    ]
    if constraints.locked_concept:
        lines.append(f"- Concept/method phải giữ: {constraints.locked_concept}")
    if constraints.locked_fingerprint:
        lines.append(
            f"- Pattern mục tiêu (đã chuẩn hóa số): {constraints.locked_fingerprint}"
        )
    if constraints.avoid_patterns:
        lines.append("- Không viết lại các pattern đã dùng ở câu khác:")
        for pattern in constraints.avoid_patterns[:8]:
            lines.append(f"  • {pattern}")
    if constraints.prior_reject_reasons:
        reasons = ", ".join(constraints.prior_reject_reasons[:8])
        lines.append(f"- Tránh các lỗi đã gặp: {reasons}")
        if any(
            reason in {"llm_verifier_conflict", "llm_verifier_unsure"}
            for reason in constraints.prior_reject_reasons
        ):
            lines.append(
                "- Đáp án đúng sau khi giải phải là đúng một trong bốn lựa chọn A–D; "
                "model_answer khớp lựa chọn đó (không None/NONE)."
            )
        if "essay_stem_invalid" in constraints.prior_reject_reasons:
            lines.append(
                "- Đề trước sai toán (bắt chứng minh điều không đúng hoặc hỏi đối tượng "
                "không tồn tại). Viết lại giả thiết và các ý; chỉ bắt chứng minh điều "
                "suy ra được từ giả thiết."
            )
    return "\n".join(lines) + "\n"


def _batch_messages(
    system_prompt: str,
    blueprints: list[QuestionBlueprint],
    contexts: dict[int, GenerationContext],
) -> list[dict[str, object]]:
    kind = {
        QuestionKind.MCQ: "trắc nghiệm",
        QuestionKind.TRUE_FALSE: "đúng/sai nhiều mệnh đề",
        QuestionKind.ESSAY: "tự luận",
    }[blueprints[0].question_type]
    slot_blocks: list[str] = []
    hint_parts: list[str] = []
    for slot in blueprints:
        context = contexts.get(slot.sequence) or GenerationContext()
        hint_parts.append(context.prompt_text)
        knowledge = context.prompt_text or "Không có mục tri thức phù hợp."
        slot_blocks.append(
            f"- sequence={slot.sequence}; chủ đề: {slot.topic}; "
            f"mức độ: {slot.difficulty.level_label()}; điểm: {slot.score}\n"
            "Kiến thức tham khảo của slot này (không được chép đề mẫu):\n"
            f"{knowledge}"
        )
    sequences = ", ".join(str(slot.sequence) for slot in blueprints)
    concept_hints = _concept_hints("\n".join(hint_parts))
    user = (
        f"Loại câu: {kind}\n"
        f"Số câu cần viết: {len(blueprints)}\n"
        f"Các sequence bắt buộc: {sequences}\n"
        "Danh sách slot:\n"
        f"{chr(10).join(slot_blocks)}\n"
        "Gợi ý phân tán dạng bài (Concept — chỉ định hướng, không chép đề mẫu):\n"
        f"{concept_hints}\n"
        f"{_REGION_HINT}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user},
    ]


def _concept_hints(prompt_text: str) -> str:
    concepts: list[str] = []
    seen: set[str] = set()
    for line in (prompt_text or "").splitlines():
        if not line.startswith("Concept:"):
            continue
        concept = line.removeprefix("Concept:").strip()
        if not concept or concept in seen:
            continue
        seen.add(concept)
        concepts.append(f"- {concept}")
        if len(concepts) >= 8:
            break
    return "\n".join(concepts) if concepts else "- (không có concept gợi ý)"


def _index_mcq_batch(
    parsed: McqBatchDraft | McqBatchDraftWithSolution,
    *,
    include_solution: bool,
) -> dict[int, McqDraft]:
    by_sequence: dict[int, McqDraft] = {}
    for item in parsed.items:
        if include_solution:
            if not isinstance(item, SequencedMcqDraftWithSolution):
                continue
            by_sequence[item.sequence] = McqDraftWithSolution(
                stem=item.stem,
                choices=item.choices,
                solution=item.solution,
                model_answer=item.model_answer,
            )
        elif isinstance(item, SequencedMcqDraft):
            by_sequence[item.sequence] = McqDraft(stem=item.stem, choices=item.choices)
    return by_sequence


def _index_true_false_batch(
    parsed: TrueFalseBatchDraft | TrueFalseBatchDraftWithSolution,
    *,
    include_solution: bool,
) -> dict[int, TrueFalseDraft | TrueFalseDraftWithSolution]:
    by_sequence: dict[int, TrueFalseDraft | TrueFalseDraftWithSolution] = {}
    for item in parsed.items:
        if include_solution:
            if not isinstance(item, SequencedTrueFalseDraftWithSolution):
                continue
            by_sequence[item.sequence] = TrueFalseDraftWithSolution(
                stem=item.stem,
                solution=item.solution,
                statements=item.statements,
            )
        elif isinstance(item, SequencedTrueFalseDraft):
            by_sequence[item.sequence] = TrueFalseDraft(
                stem=item.stem,
                statements=item.statements,
            )
    return by_sequence
