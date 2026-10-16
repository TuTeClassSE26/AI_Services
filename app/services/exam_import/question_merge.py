"""Merge page-split essay / MCQ questions after per-page GPT resolve.

Port of Math ``merge_split_essay_questions`` adapted to ``StructuredQuestion``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from app.schemas.exam_imports import (
    BlockType,
    DocumentBlock,
    QuestionChoice,
    QuestionStatement,
    StructuredQuestion,
)

_ITEM_START = re.compile(r"(?im)^\s*a\)\s")
_HAS_CAU = re.compile(r"(?i)\bCâu\s+\d+")
_HAS_ITEMS = re.compile(r"(?im)^\s*[a-d]\)\s")
_STATEMENT_LINE = re.compile(r"(?i)^\s*(?:\(([a-h])\)|([a-h])\))\s*(.*)$")
_CAU_NUM_RE = re.compile(r"(?i)\bCâu\s*(\d+)")
_MCQ_LABELS = frozenset({"A", "B", "C", "D"})
_MCQ_CHOICE_LABEL_RE = re.compile(r"(?i)^\s*([A-D])[\.\)]\s*")


@dataclass(frozen=True, slots=True)
class UnfinishedQuestion:
    """Stem (and optional partial MCQ choices) carried to the next page for GPT."""

    stem: str
    kind: Literal["dung_sai", "mcq"] = "dung_sai"
    choices: tuple[QuestionChoice, ...] = ()
    source_block_ids: tuple[UUID, ...] = ()
    sequence: int | None = None
    image: str | None = None


def stem_has_cau(content: str) -> bool:
    """Check whether the stem contains a numbered question marker."""
    return bool(_HAS_CAU.search(content or ""))


def stem_has_items(content: str) -> bool:
    """Check whether the stem contains subquestion markers."""
    return bool(_HAS_ITEMS.search(content or ""))


def is_orphan_items(content: str) -> bool:
    """Essay body that starts with a) and has no 'Câu N' header."""
    text = (content or "").strip()
    if not text or stem_has_cau(text):
        return False
    return bool(_ITEM_START.match(text))


def is_incomplete_dung_sai_stem(content: str) -> bool:
    """Stem with Câu but missing a)b)c)d) — typical page-break split."""
    text = (content or "").strip()
    if not text or not stem_has_cau(text):
        return False
    return not stem_has_items(text)


def is_incomplete_dung_sai_question(question: StructuredQuestion) -> bool:
    """True when a đúng/sai item still lacks its statement list."""
    if question.statements:
        return False
    return is_incomplete_dung_sai_stem(question.stem)


def split_stem_statements(stem: str) -> tuple[str, list[QuestionStatement]]:
    """Lift ``a)`` lines out of a stem into statement objects."""
    head: list[str] = []
    statements: list[QuestionStatement] = []
    for raw_line in (stem or "").splitlines():
        match = _STATEMENT_LINE.match(raw_line.strip())
        if match:
            label = (match.group(1) or match.group(2) or "").lower()
            content = (match.group(3) or "").strip() or "…"
            statements.append(QuestionStatement(id=label, content=content))
            continue
        if statements and raw_line.strip():
            last = statements[-1]
            statements[-1] = last.model_copy(
                update={"content": f"{last.content} {raw_line.strip()}".strip()}
            )
            continue
        head.append(raw_line)
    return "\n".join(head).strip(), statements


def _merge_statements(
    left: list[QuestionStatement],
    right: list[QuestionStatement],
) -> list[QuestionStatement]:
    by_id: dict[str, QuestionStatement] = {}
    order: list[str] = []
    for statement in [*left, *right]:
        label = statement.id.strip().lower()
        if label not in by_id:
            order.append(label)
            by_id[label] = statement.model_copy(update={"id": label})
            continue
        existing = by_id[label]
        longer = (
            statement if len(statement.content) > len(existing.content) else existing
        )
        ids = list(
            dict.fromkeys([*existing.source_block_ids, *statement.source_block_ids])
        )
        by_id[label] = longer.model_copy(update={"id": label, "source_block_ids": ids})
    return [by_id[label] for label in order]


def mcq_choice_labels(question: StructuredQuestion) -> set[str]:
    """Extract labels from multiple choice options."""
    labels: set[str] = set()
    for choice in question.choices:
        label = (choice.label or "").strip().upper()[:1]
        if label in _MCQ_LABELS:
            labels.add(label)
    return labels


def is_incomplete_mcq(question: StructuredQuestion) -> bool:
    """MCQ with Câu stem but fewer than four A–D options (page-break split)."""
    labels = mcq_choice_labels(question)
    if not labels or labels >= _MCQ_LABELS:
        return False
    stem = (question.stem or "").strip()
    if stem_has_cau(stem):
        return True
    return len(stem) > 12


def is_orphan_mcq_choices(question: StructuredQuestion) -> bool:
    """Next-page fragment: A–D options without a Câu header."""
    labels = mcq_choice_labels(question)
    if not labels:
        return False
    stem = (question.stem or "").strip()
    if stem_has_cau(stem):
        return False
    if stem and not _MCQ_CHOICE_LABEL_RE.match(stem):
        return False
    return True


def cau_number(stem: str) -> int | None:
    """Extract the numbered question index from a stem."""
    match = _CAU_NUM_RE.search(stem or "")
    return int(match.group(1)) if match else None


def cau_numbers_in_blocks(blocks: list[DocumentBlock]) -> set[int]:
    """Distinct Câu N markers found in TEXT blocks."""
    numbers: set[int] = set()
    for block in blocks:
        if block.block_type != BlockType.TEXT:
            continue
        text = block.text or ""
        for match in _CAU_NUM_RE.finditer(text):
            numbers.add(int(match.group(1)))
    return numbers


def cau_numbers_in_questions(questions: list[StructuredQuestion]) -> set[int]:
    """Collect numbered question indices from parsed questions."""
    numbers: set[int] = set()
    for question in questions:
        number = cau_number(question.stem or "")
        if number is not None:
            numbers.add(number)
    return numbers


def pages_for_cau_numbers(
    blocks: list[DocumentBlock],
    numbers: set[int],
) -> set[int]:
    """Map numbered questions to their source pages."""
    pages: set[int] = set()
    if not numbers:
        return pages
    for block in blocks:
        if block.block_type != BlockType.TEXT:
            continue
        text = block.text or ""
        for number in numbers:
            if re.search(rf"(?i)\bCâu\s*{number}\b", text):
                pages.add(block.page_number)
    return pages


def unfinished_from_last_question(
    questions: list[StructuredQuestion],
) -> UnfinishedQuestion | None:
    """Detect whether the final parsed question is incomplete."""
    if not questions:
        return None
    last = questions[-1]
    if is_incomplete_mcq(last):
        return UnfinishedQuestion(
            stem=last.stem,
            kind="mcq",
            choices=tuple(last.choices),
            source_block_ids=tuple(last.source_block_ids),
            sequence=last.sequence,
            image=last.image,
        )
    if is_incomplete_dung_sai_question(last):
        return UnfinishedQuestion(
            stem=last.stem,
            kind="dung_sai",
            source_block_ids=tuple(last.source_block_ids),
            sequence=last.sequence,
            image=last.image,
        )
    return None


def _merge_choices(
    left: list[QuestionChoice],
    right: list[QuestionChoice],
) -> list[QuestionChoice]:
    by_label: dict[str, QuestionChoice] = {}
    for choice in left + right:
        label = (choice.label or "").strip().upper()[:1]
        if label not in _MCQ_LABELS:
            continue
        existing = by_label.get(label)
        if existing is None or len(choice.content or "") > len(existing.content or ""):
            merged_ids = list(
                dict.fromkeys(
                    [*existing.source_block_ids, *choice.source_block_ids]
                    if existing is not None
                    else choice.source_block_ids
                )
            )
            by_label[label] = choice.model_copy(
                update={"label": label, "source_block_ids": merged_ids}
            )
    return [by_label[label] for label in ("A", "B", "C", "D") if label in by_label]


def _should_merge_mcq_pair(
    previous: StructuredQuestion,
    current: StructuredQuestion,
) -> bool:
    if not is_incomplete_mcq(previous):
        return False
    if is_orphan_mcq_choices(current):
        return True
    prev_num = cau_number(previous.stem)
    curr_num = cau_number(current.stem)
    if prev_num is not None and prev_num == curr_num and mcq_choice_labels(current):
        return True
    return False


def merge_split_mcq_questions(
    questions: list[StructuredQuestion],
) -> list[StructuredQuestion]:
    """Merge MCQ choice fragments from the next page into an incomplete MCQ."""
    if not questions:
        return questions
    out: list[StructuredQuestion] = []
    for question in questions:
        if out and _should_merge_mcq_pair(out[-1], question):
            prev = out[-1]
            merged_choices = _merge_choices(prev.choices, question.choices)
            source_ids = list(
                dict.fromkeys([*prev.source_block_ids, *question.source_block_ids])
            )
            answers = prev.answers or question.answers
            answer = prev.answer or question.answer
            out[-1] = prev.model_copy(
                update={
                    "stem": prev.stem or question.stem,
                    "choices": merged_choices,
                    "source_block_ids": source_ids,
                    "image": prev.image or question.image,
                    "answers": answers,
                    "answer": answer,
                    "question_type": prev.question_type or question.question_type,
                }
            )
            continue
        out.append(question)
    return out


def merge_split_questions(
    questions: list[StructuredQuestion],
) -> list[StructuredQuestion]:
    """Merge page-split Đúng/Sai essays and cross-page MCQ fragments."""
    return merge_split_mcq_questions(merge_split_essay_questions(questions))


def merge_split_essay_questions(
    questions: list[StructuredQuestion],
) -> list[StructuredQuestion]:
    """Merge orphan / rebuilt a)b)c)d) essays into the previous incomplete stem."""
    if not questions:
        return questions
    out: list[StructuredQuestion] = []
    for question in questions:
        if out and _looks_essay_like(out[-1]) and _looks_essay_like(question):
            prev = out[-1]
            if is_incomplete_dung_sai_question(prev):
                if is_orphan_items(question.stem) or question.statements:
                    source_ids = list(
                        dict.fromkeys(
                            [*prev.source_block_ids, *question.source_block_ids]
                        )
                    )
                    _, orphan_statements = split_stem_statements(question.stem)
                    statements = _merge_statements(
                        list(prev.statements),
                        list(question.statements) or orphan_statements,
                    )
                    out[-1] = prev.model_copy(
                        update={
                            "stem": prev.stem,
                            "statements": statements,
                            "question_type": (
                                "true_false" if statements else prev.question_type
                            ),
                            "source_block_ids": source_ids,
                            "choices": [],
                            "answer": prev.answer or question.answer,
                        }
                    )
                    continue
                if stem_has_cau(question.stem) and (
                    stem_has_items(question.stem) or question.statements
                ):
                    source_ids = list(
                        dict.fromkeys(
                            [*prev.source_block_ids, *question.source_block_ids]
                        )
                    )
                    stem, lifted = split_stem_statements(question.stem)
                    statements = question.statements or lifted
                    out[-1] = question.model_copy(
                        update={
                            "stem": stem or question.stem,
                            "statements": statements,
                            "question_type": (
                                "true_false" if statements else question.question_type
                            ),
                            "source_block_ids": source_ids or question.source_block_ids,
                            "choices": [] if statements else question.choices,
                            "answer": question.answer or prev.answer,
                        }
                    )
                    continue
        out.append(question)
    return out


def renumber_sequences(
    questions: list[StructuredQuestion],
) -> list[StructuredQuestion]:
    """Assign sequence 1..N in document order (after merge)."""
    return [
        question.model_copy(update={"sequence": index})
        for index, question in enumerate(questions, start=1)
    ]


def question_section_label(question: StructuredQuestion) -> str:
    """Return ``metadata.section.label`` when present."""
    section = (question.metadata or {}).get("section") or {}
    if isinstance(section, dict):
        return str(section.get("label") or "").strip()
    return ""


def sort_questions_by_source_order(
    questions: list[StructuredQuestion],
    blocks: list[DocumentBlock],
) -> list[StructuredQuestion]:
    """Put questions back into Mathpix/extractor ``blocks`` order.

    ``sequence`` is only the printed Câu number inside a section. It is never
    used as a sort key.
    """
    order = {block.block_id: index for index, block in enumerate(blocks)}

    def key(question: StructuredQuestion) -> int:
        indexes = [
            order[block_id]
            for block_id in question.source_block_ids
            if block_id in order
        ]
        return min(indexes) if indexes else 10**9

    return sorted(questions, key=key)


def _looks_essay_like(question: StructuredQuestion) -> bool:
    """True/False or short-answer style: no A/B/C/D choice list."""
    if not question.choices:
        return True
    labels = {c.label.strip().upper() for c in question.choices if c.label}
    return not labels.intersection({"A", "B", "C", "D"})
