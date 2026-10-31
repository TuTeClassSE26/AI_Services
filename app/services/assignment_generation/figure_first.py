"""Write hidden figure data first, then keep the student stem free of that data."""

from __future__ import annotations

import re

from app.schemas.assignment_generation import (
    EssayDraft,
    FigureSourceDraft,
    GeneratedEssay,
    GeneratedMcq,
    GeneratedTrueFalse,
    McqDraft,
    McqDraftWithSolution,
    QuestionBlueprint,
    QuestionKind,
    TrueFalseDraft,
    TrueFalseDraftWithSolution,
    VerificationStatus,
    VisualRole,
)
from app.schemas.stem_visual import FinalQuestionSnapshot
from app.services.assignment_generation.context_builder import GenerationContext
from app.services.assignment_generation.generators import StructuredLLM
from app.services.assignment_generation.visual_affinity import FigureFamily
from app.services.stem_visual.need_assessor import references_provided_visual
from app.services.stem_visual.problem_extractor import RuleBasedProblemExtractor
from app.services.stem_visual.problem_validator import DefaultProblemValidator

FIGURE_DATA_MARKER = (
    "\nDữ kiện trong hình (học sinh chỉ thấy hình vẽ; lời giải phải đọc dữ kiện từ hình, "
    "không chép lại công thức hay số liệu này): "
)

_FIGURE_SYSTEM = """You write the data of ONE figure for a Vietnamese high-school math item.
Return figure_source: one or two short Vietnamese sentences that fully define the figure,
in exactly the same shape as the example (same keywords, explicit numbers, formulas in plain text).
Change the numbers. Do not write a question, a solution, or any instruction to the student.
Do not use $ signs or LaTeX commands."""


class FigureMcqDraft(McqDraft):
    """One-call MCQ draft with its figure source."""

    figure_source: str


class FigureMcqDraftWithSolution(McqDraftWithSolution):
    """One-call MCQ draft with an unverified answer and figure source."""

    figure_source: str


class FigureTrueFalseDraft(TrueFalseDraft):
    """One-call true/false draft with its figure source."""

    figure_source: str


class FigureTrueFalseDraftWithSolution(TrueFalseDraftWithSolution):
    """One-call true/false draft with unverified verdicts and figure source."""

    figure_source: str


class FigureEssayDraft(EssayDraft):
    """One-call essay stem with its figure source."""

    figure_source: str


async def generate_figure_question_draft(
    llm: StructuredLLM,
    blueprint: QuestionBlueprint,
    context: GenerationContext,
    family: FigureFamily,
    *,
    include_solution: bool,
    example: str,
) -> (
    FigureMcqDraft
    | FigureMcqDraftWithSolution
    | FigureTrueFalseDraft
    | FigureTrueFalseDraftWithSolution
    | FigureEssayDraft
):
    """Write figure data and its dependent question in one model response."""
    response_model: (
        type[FigureMcqDraft]
        | type[FigureMcqDraftWithSolution]
        | type[FigureTrueFalseDraft]
        | type[FigureTrueFalseDraftWithSolution]
        | type[FigureEssayDraft]
    )
    if blueprint.question_type == QuestionKind.MCQ:
        response_model = (
            FigureMcqDraftWithSolution if include_solution else FigureMcqDraft
        )
        shape = "Write a stem and exactly four choices A-D."
        shape += (
            " Also return a short solution and one unverified model_answer label."
            if include_solution
            else " Do not return an answer or solution."
        )
    elif blueprint.question_type == QuestionKind.TRUE_FALSE:
        response_model = (
            FigureTrueFalseDraftWithSolution
            if include_solution
            else FigureTrueFalseDraft
        )
        shape = "Write a stem and four true/false statements."
        shape += (
            " Also return a short solution and unverified model_is_correct for each statement."
            if include_solution
            else " Do not return verdicts or a solution."
        )
    else:
        response_model = FigureEssayDraft
        shape = "Write only the essay problem stem; no answer or rubric."
    parsed = await llm.create_structured_completion(
        messages=[
            {
                "role": "system",
                "content": (
                    "Create one Vietnamese high-school math question with a figure. "
                    "First choose figure_source: one or two short Vietnamese sentences, "
                    "using exactly the example's shape and keywords, with changed numbers. "
                    "Use plain text without LaTeX for figure_source. "
                    "Then write the question from that exact figure_source. "
                    "The student stem must refer to the figure and must not repeat its "
                    "formulas, coordinates, or numeric data. "
                    f"{shape} Do not reveal the figure data in student-facing text."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Chủ đề: {blueprint.topic}\n"
                    f"Loại hình: {family.name}\n"
                    f"Mức độ: {blueprint.difficulty.level_label()}\n"
                    f"Mẫu dữ kiện hình: {example}\n"
                    "Kiến thức tham khảo (không chép đề mẫu):\n"
                    f"{context.prompt_text or 'Không có mục tri thức phù hợp.'}\n"
                ),
            },
        ],
        response_model=response_model,
        temperature=0.7,
    )
    if not isinstance(parsed, response_model):
        raise TypeError("Figure question generator returned an unexpected payload")
    return parsed


_DATA_FRAGMENTS = (
    r"(?:y|f\s*\(\s*x\s*\))\s*=\s*[\dxyzt\s+\-*/^().√]+",
    r"\b[A-Z]\s*\(\s*-?\d[^)]*\)",
    r"\b[A-Z]{2}\s*=\s*\d+(?:[.,]\d+)?",
    r"[\dxyzt][\dxyzt\s+\-*/^.]*[≤≥<>]=?\s*-?[\dxyzt.]+",
    r"[\[(]\s*-?\d[^\])]*[\])]",
)


def _compact(text: str) -> str:
    return re.sub(r"[\s$\\{}]", "", text).casefold()


def figure_data_fragments(figure_source: str) -> list[str]:
    """Formulas, coordinates, lengths, and intervals that only the figure may show."""
    fragments: list[str] = []
    for pattern in _DATA_FRAGMENTS:
        for match in re.finditer(pattern, figure_source):
            compact = _compact(match.group(0)).rstrip(".,")
            if (
                len(compact) >= 3
                and re.search(r"\d", compact)
                and compact not in fragments
            ):
                fragments.append(compact)
    return fragments


def stem_leaks_figure_data(stem: str, figure_source: str) -> bool:
    """True when the stem restates data the student should read from the figure."""
    compact_stem = _compact(stem)
    return any(
        fragment in compact_stem for fragment in figure_data_fragments(figure_source)
    )


def stem_is_figure_dependent(stem: str, figure_source: str) -> bool:
    """The stem must point at the figure and must not copy its data."""
    return references_provided_visual(stem) and not stem_leaks_figure_data(
        stem, figure_source
    )


def _student_texts(
    question: GeneratedMcq | GeneratedTrueFalse | GeneratedEssay,
) -> list[str]:
    texts = [question.stem]
    if isinstance(question, GeneratedMcq):
        texts.extend(choice.content for choice in question.choices)
        texts.append(question.solution)
    elif isinstance(question, GeneratedTrueFalse):
        texts.extend(statement.content for statement in question.statements)
        texts.append(question.solution)
    else:
        texts.append(question.final_answer)
    return [text for text in texts if text]


def question_leaks_figure_data(
    question: GeneratedMcq | GeneratedTrueFalse | GeneratedEssay,
    figure_source: str,
) -> bool:
    """True when any text a student may read restates the figure data."""
    return any(
        stem_leaks_figure_data(text, figure_source) for text in _student_texts(question)
    )


def accepts_figure_question(
    question: GeneratedMcq | GeneratedTrueFalse | GeneratedEssay,
    figure_source: str,
) -> bool:
    """Keep a figure question only when it is verified and readable only from the figure."""
    return (
        question.verification_status == VerificationStatus.PASSED
        and references_provided_visual(question.stem)
        and not question_leaks_figure_data(question, figure_source)
    )


def strip_figure_data(text: str, figure_source: str) -> str:
    """Remove copied figure formulas from student-facing text."""
    cleaned = split_figure_data(text or "")
    fragments = set(figure_data_fragments(figure_source))
    if not cleaned or not fragments:
        return cleaned

    def _drop(match: re.Match[str]) -> str:
        compact = _compact(match.group(0)).rstrip(".,")
        if compact in fragments or any(fragment in compact for fragment in fragments):
            return ""
        return match.group(0)

    for pattern in _DATA_FRAGMENTS:
        cleaned = re.sub(pattern, _drop, cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip(" ,;:\n")


def salvage_figure_question(
    question: GeneratedMcq | GeneratedTrueFalse | GeneratedEssay,
    figure_source: str,
) -> GeneratedMcq | GeneratedTrueFalse | GeneratedEssay:
    """Keep a passed item when the reviewer only leaked the formula into the solution."""
    updates: dict[str, object] = {"stem": split_figure_data(question.stem)}
    if isinstance(question, GeneratedMcq):
        updates["solution"] = strip_figure_data(question.solution, figure_source)
        if not updates["solution"]:
            updates["solution"] = (
                "Từ hình vẽ, chọn phương án đúng với đặc điểm của đồ thị."
            )
    elif isinstance(question, GeneratedTrueFalse):
        updates["solution"] = strip_figure_data(question.solution, figure_source)
    else:
        updates["final_answer"] = strip_figure_data(
            question.final_answer, figure_source
        )
    return question.model_copy(update=updates)


def demote_figure_question_to_text(
    question: GeneratedMcq | GeneratedTrueFalse | GeneratedEssay,
    figure_source: str,
) -> GeneratedMcq | GeneratedTrueFalse | GeneratedEssay:
    """Keep the last draft as a text item instead of regenerating the slot."""
    stem = split_figure_data(question.stem)
    source = figure_source.strip()
    if source and _compact(source) not in _compact(stem):
        stem = f"{source} {stem}".strip()
    return question.model_copy(
        update={
            "stem": stem,
            "visual_role": VisualRole.NONE,
            "figure_source": None,
        }
    )


def with_figure_data(stem: str, figure_source: str) -> str:
    """Stem plus hidden figure data, used only for answer checking."""
    return f"{split_figure_data(stem)}{FIGURE_DATA_MARKER}{figure_source.strip()}"


def split_figure_data(stem: str) -> str:
    """Drop the hidden figure data appended for answer checking."""
    return stem.split(FIGURE_DATA_MARKER, 1)[0].rstrip()


async def figure_domain(figure_source: str, question_type: QuestionKind) -> str | None:
    """Return the ProblemData domain when a template can draw this figure."""
    snapshot = FinalQuestionSnapshot(
        job_id="figure-check",
        sequence=1,
        question_type=question_type,
        stem=figure_source,
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="figure-check",
    )
    extracted = await RuleBasedProblemExtractor().extract_problem_data(snapshot)
    if not extracted.is_successful or extracted.candidate_data is None:
        return None
    if (
        not DefaultProblemValidator()
        .validate_problem(snapshot, extracted.candidate_data)
        .is_valid
    ):
        return None
    return extracted.candidate_data.domain


async def generate_figure_source(
    llm: StructuredLLM,
    blueprint: QuestionBlueprint,
    context: GenerationContext,
    family: FigureFamily,
    *,
    example: str | None = None,
    previous_failed: str | None = None,
) -> str:
    """Ask the model for the figure data that the stem will refer to."""
    sample = example or family.example
    retry_hint = ""
    if previous_failed:
        retry_hint = (
            "Lần trước không đúng khuôn mẫu vẽ. Chép đúng dạng câu mẫu, chỉ đổi số. "
            f"Bản trước: {previous_failed}\n"
        )
    user = (
        f"Chủ đề: {blueprint.topic}\n"
        f"Mức độ: {blueprint.difficulty.level_label()}\n"
        f"Mẫu dữ kiện hình (giữ đúng dạng, đổi số): {sample}\n"
        f"{retry_hint}"
        "Kiến thức tham khảo (không chép đề mẫu):\n"
        f"{context.prompt_text or 'Không có mục tri thức phù hợp.'}\n"
    )
    parsed = await llm.create_structured_completion(
        messages=[
            {"role": "system", "content": _FIGURE_SYSTEM},
            {"role": "user", "content": user},
        ],
        response_model=FigureSourceDraft,
        temperature=0.7,
    )
    if not isinstance(parsed, FigureSourceDraft):
        raise TypeError("Figure source generator returned an unexpected payload")
    return parsed.figure_source.replace("$", "").strip()
