"""Give questions the points their exam section prints ("Phần I ... mỗi câu 2 điểm").

The deterministic parser cuts questions at "Câu N" and never sees section headings, so
points written per section were lost and the Backend split 10 points evenly. This runs on
the final question list, with the document blocks in reading order:

- "mỗi câu 2 điểm" in a section heading gives each question of that section 2 points;
- "Phần II. Tự luận (6 điểm)" splits 6 points over the section's questions, minus the
  points some of them already print ("Câu 4 (2,5 điểm)");
- a question that still has no points while others do gets an equal share of what is
  left of 10 (the Backend total), so it is not counted as 1 point next to 2-point items.

Points a question prints itself are never changed.
"""

from __future__ import annotations

import re
import unicodedata
from uuid import UUID

from app.schemas.exam_imports import DocumentBlock, StructuredQuestion

TOTAL_POINTS = 10.0
_NUMBER = r"(\d+(?:[.,]\d+)?)"
# "Phần I", "PHẦN 2", "Phần A", "Phần trắc nghiệm / tự luận / đúng sai / trả lời ngắn".
# A plain sentence such as "Phần còn lại của mảnh vườn ..." inside a question is not a
# heading: treating it as one cut the real section short.
_SECTION_HEADING = re.compile(
    r"^\s*(?:#+\s*)?(?:\*\*)?\s*(?:ph[ầa]n|part)\s*"
    r"(?:[IVX]+\b|\d+\b|[A-D]\b|tr[ắa]c\s*nghi[ệe]m|t[ựu]\s*lu[ậa]n|[đd][úu]ng|tr[ảa]\s*l[ờo]i)"
    r"|^\s*(?:#+\s*)?[IVX]+\s*[.)]",
    re.IGNORECASE,
)
_PER_QUESTION = re.compile(
    rf"mỗi\s+câu(?:\s+hỏi)?\s*(?:đúng\s*)?(?:được\s*)?[:\-]?\s*{_NUMBER}\s*(?:điểm|đ)\b",
    re.IGNORECASE,
)
_SECTION_TOTAL = re.compile(rf"{_NUMBER}\s*điểm", re.IGNORECASE)


class _Section:
    def __init__(self, position: int, per_question: float | None, total: float | None):
        self.position = position
        self.per_question = per_question
        self.total = total


def _number(text: str) -> float:
    return float(text.replace(",", "."))


def _sections(blocks: list[DocumentBlock]) -> list[_Section]:
    sections: list[_Section] = []
    for index, block in enumerate(blocks):
        text = unicodedata.normalize("NFC", (block.text or "").strip())
        if not text or not _SECTION_HEADING.search(text):
            continue
        per_question = _PER_QUESTION.search(text)
        total = None if per_question else _SECTION_TOTAL.search(text)
        sections.append(
            _Section(
                index,
                _number(per_question.group(1)) if per_question else None,
                _number(total.group(1)) if total else None,
            )
        )
    return sections


def _first_position(question: StructuredQuestion, order: dict[UUID, int]) -> int | None:
    positions = [order[b] for b in question.source_block_ids if b in order]
    return min(positions) if positions else None


def apply_section_scores(
    questions: list[StructuredQuestion], blocks: list[DocumentBlock]
) -> list[StructuredQuestion]:
    """Fill missing ``score`` from section headings; returns the same list."""
    if not questions:
        return questions
    sections = _sections(blocks)
    order = {block.block_id: index for index, block in enumerate(blocks)}

    members: dict[int, list[StructuredQuestion]] = {}
    for question in questions:
        position = _first_position(question, order)
        if position is None:
            continue
        owner = None
        for section_index, section in enumerate(sections):
            if section.position <= position:
                owner = section_index
        if owner is not None:
            members.setdefault(owner, []).append(question)

    for section_index, items in members.items():
        section = sections[section_index]
        unscored = [q for q in items if q.score is None]
        if not unscored:
            continue
        if section.per_question is not None and section.per_question > 0:
            for question in unscored:
                question.score = section.per_question
        elif section.total is not None:
            remaining = section.total - sum(q.score or 0.0 for q in items)
            if remaining > 0:
                for question in unscored:
                    question.score = round(remaining / len(unscored), 4)

    scored = [q for q in questions if q.score is not None]
    unscored = [q for q in questions if q.score is None]
    if scored and unscored:
        remaining = TOTAL_POINTS - sum(q.score or 0.0 for q in scored)
        share = (
            remaining / len(unscored)
            if remaining > 0
            else sum(q.score or 0.0 for q in scored) / len(scored)
        )
        for question in unscored:
            question.score = round(share, 4)
    return questions
