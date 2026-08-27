"""Merge page-split essay / Đúng-Sai questions after per-page GPT resolve.

Port of Math ``merge_split_essay_questions`` adapted to ``StructuredQuestion``.
"""

from __future__ import annotations

import re

from app.schemas.exam_imports import StructuredQuestion

_ITEM_START = re.compile(r"(?im)^\s*a\)\s")
_HAS_CAU = re.compile(r"(?i)\bCâu\s+\d+")
_HAS_ITEMS = re.compile(r"(?im)^\s*[a-d]\)\s")


def stem_has_cau(content: str) -> bool:
    return bool(_HAS_CAU.search(content or ""))


def stem_has_items(content: str) -> bool:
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
            if is_incomplete_dung_sai_stem(prev.stem):
                if is_orphan_items(question.stem):
                    merged_stem = prev.stem.rstrip() + "\n\n" + question.stem.lstrip()
                    source_ids = list(
                        dict.fromkeys([*prev.source_block_ids, *question.source_block_ids])
                    )
                    out[-1] = prev.model_copy(
                        update={
                            "stem": merged_stem,
                            "source_block_ids": source_ids,
                            "choices": prev.choices or question.choices,
                            "answer": prev.answer or question.answer,
                        }
                    )
                    continue
                if stem_has_cau(question.stem) and stem_has_items(question.stem):
                    source_ids = list(
                        dict.fromkeys([*prev.source_block_ids, *question.source_block_ids])
                    )
                    out[-1] = question.model_copy(
                        update={
                            "source_block_ids": source_ids or question.source_block_ids,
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


def _looks_essay_like(question: StructuredQuestion) -> bool:
    """True/False or short-answer style: no A/B/C/D choice list."""
    if not question.choices:
        return True
    labels = {c.label.strip().upper() for c in question.choices if c.label}
    return not labels.intersection({"A", "B", "C", "D"})
