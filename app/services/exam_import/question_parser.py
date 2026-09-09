"""Deterministic exam question parser for Vietnamese high-school papers."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from uuid import UUID

from app.schemas.exam_imports import (
    BlockType,
    DocumentBlock,
    QuestionChoice,
    StructuredQuestion,
)
from app.services.exam_import.markdown_math import (
    first_markdown_image_filename,
    markdown_image,
    needs_stem_newline,
    normalize_math_delimiters_outside_tables,
)

_QUESTION_MARKER = re.compile(
    r"^(?:câu|question|bài)\s+(\d+)\s*[.:)\-]?\s*(.*)$",
    re.IGNORECASE,
)
_SECTION_MARKER = re.compile(
    r"^phần\s+([ivx]+|\d+)\b(.*)$",
    re.IGNORECASE,
)
_MCQ_CHOICE = re.compile(r"^([A-D])[\.)]\s*(.*)$")
_TF_PART = re.compile(r"^([a-d])[\)\.]\s*(.*)$")
_ITEMIZE_BEGIN = re.compile(r"^\\begin\{itemize\}", re.IGNORECASE)
_ITEMIZE_END = re.compile(r"^\\end\{itemize\}", re.IGNORECASE)
_ITEM_CHOICE = re.compile(r"^\\item\[([A-Da-d])\.?\]\s*(.*)$")
_INLINE_QUESTION = re.compile(
    r"(?:câu|question|bài)\s+(\d+)\s*[.:)\-]",
    re.IGNORECASE,
)

_CONFIDENCE_THRESHOLD = 0.7
_TRUE_FALSE_SECTIONS = frozenset({"ii", "2"})
_MCQ_SECTIONS = frozenset({"i", "1", ""})


@dataclass
class ParsedQuestionDraft:
    sequence: int | None
    stem_parts: list[str] = field(default_factory=list)
    choices: list[QuestionChoice] = field(default_factory=list)
    source_block_ids: list[UUID] = field(default_factory=list)
    ambiguous: bool = False
    reasons: list[str] = field(default_factory=list)
    section: str = ""
    page_numbers: list[int] = field(default_factory=list)

    def add_block(self, block: DocumentBlock) -> None:
        if block.block_id not in self.source_block_ids:
            self.source_block_ids.append(block.block_id)
        if block.page_number not in self.page_numbers:
            self.page_numbers.append(block.page_number)
        if _block_is_low_confidence(block):
            self.mark_ambiguous("low_confidence")

    def mark_ambiguous(self, reason: str) -> None:
        self.ambiguous = True
        if reason not in self.reasons:
            self.reasons.append(reason)

    def stem(self) -> str:
        return _join_stem_parts(self.stem_parts)

    def to_structured(self) -> StructuredQuestion | None:
        stem = (
            normalize_math_delimiters_outside_tables(self.stem()) or "[unparsed stem]"
        )
        if not self.source_block_ids:
            return None
        metadata: dict[str, object] = {}
        if self.ambiguous:
            metadata["ambiguous"] = True
            metadata["ambiguous_reasons"] = list(self.reasons)
        if self.section:
            metadata["section"] = self.section
        choices = [
            QuestionChoice(
                label=choice.label,
                content=normalize_math_delimiters_outside_tables(choice.content),
                source_block_ids=list(choice.source_block_ids),
            )
            for choice in self.choices
        ]
        return StructuredQuestion(
            sequence=self.sequence,
            stem=stem,
            choices=choices,
            answer=None,
            image=first_markdown_image_filename(stem),
            source_block_ids=list(self.source_block_ids),
            metadata=metadata,
        )


@dataclass(frozen=True, slots=True)
class ParseResult:
    questions: tuple[StructuredQuestion, ...]
    ambiguous_questions: tuple[StructuredQuestion, ...]
    certain_questions: tuple[StructuredQuestion, ...]
    unassigned_block_ids: tuple[UUID, ...]


class DeterministicQuestionParser:
    """Regex + state machine parser for ``Câu N`` / A–D / PHẦN II a–d papers."""

    def parse(self, blocks: list[DocumentBlock]) -> ParseResult:
        drafts: list[ParsedQuestionDraft] = []
        current: ParsedQuestionDraft | None = None
        section = ""
        assigned: set[UUID] = set()

        for block in blocks:
            if block.block_type in {BlockType.IMAGE, BlockType.TABLE}:
                if current is None:
                    current = ParsedQuestionDraft(sequence=None, section=section)
                    current.mark_ambiguous("visual_before_question")
                    drafts.append(current)
                current.add_block(block)
                assigned.add(block.block_id)
                markdown = _visual_markdown(block)
                if markdown:
                    current.stem_parts.append(markdown)
                continue

            lines = _block_lines(block)
            for raw_line in lines:
                for line in _expand_itemize_tokens(raw_line.strip()):
                    section_match = _SECTION_MARKER.match(line)
                    if section_match:
                        section = section_match.group(1).strip().lower()
                        remainder = section_match.group(2).strip()
                        current = None
                        if remainder:
                            current = self._start_question(
                                drafts, remainder, block, section, assigned
                            )
                        continue

                    question_match = _QUESTION_MARKER.match(line)
                    if question_match:
                        current = ParsedQuestionDraft(
                            sequence=int(question_match.group(1)),
                            section=section,
                        )
                        remainder = question_match.group(2).strip()
                        current.add_block(block)
                        drafts.append(current)
                        assigned.add(block.block_id)
                        for extra in _expand_itemize_tokens(remainder):
                            current = _consume_body_line(
                                current, drafts, extra, block, section, assigned
                            )
                        continue

                    current = _consume_body_line(
                        current, drafts, line, block, section, assigned
                    )

        _apply_structure_rules(drafts)
        questions = tuple(
            question
            for draft in drafts
            if (question := draft.to_structured()) is not None
        )
        ambiguous = tuple(
            question for question in questions if question.metadata.get("ambiguous")
        )
        certain = tuple(
            question
            for question in questions
            if not question.metadata.get("ambiguous")
        )
        unassigned = tuple(
            block.block_id for block in blocks if block.block_id not in assigned
        )
        return ParseResult(
            questions=questions,
            ambiguous_questions=ambiguous,
            certain_questions=certain,
            unassigned_block_ids=unassigned,
        )


    def _start_question(
        self,
        drafts: list[ParsedQuestionDraft],
        remainder: str,
        block: DocumentBlock,
        section: str,
        assigned: set[UUID],
    ) -> ParsedQuestionDraft:
        question_match = _QUESTION_MARKER.match(remainder)
        leftover = remainder
        if question_match:
            draft = ParsedQuestionDraft(
                sequence=int(question_match.group(1)),
                section=section,
            )
            leftover = question_match.group(2).strip()
        else:
            draft = ParsedQuestionDraft(sequence=None, section=section)
            draft.mark_ambiguous("missing_question_marker")
        draft.add_block(block)
        drafts.append(draft)
        assigned.add(block.block_id)
        for extra in _expand_itemize_tokens(leftover):
            _consume_body_line(draft, drafts, extra, block, section, assigned)
        return draft


def _apply_structure_rules(drafts: list[ParsedQuestionDraft]) -> None:
    sequences = [draft.sequence for draft in drafts if draft.sequence is not None]
    seen: set[int] = set()
    previous: int | None = None
    for draft in drafts:
        if draft.sequence is None:
            draft.mark_ambiguous("missing_sequence")
            continue
        if draft.sequence in seen:
            draft.mark_ambiguous("duplicate_sequence")
        seen.add(draft.sequence)
        if previous is not None and draft.sequence > previous + 1:
            draft.mark_ambiguous("sequence_gap")
        previous = draft.sequence

        labels = [choice.label.upper() for choice in draft.choices]
        if _is_true_false_section(draft.section):
            expected = {"A", "B", "C", "D"}  # some papers use A-D in phần II
            tf_expected = {"A", "B", "C", "D"} | {"a", "b", "c", "d"}
            actual = {choice.label for choice in draft.choices}
            normalized = {label.lower() for label in actual}
            if normalized and normalized != {"a", "b", "c", "d"} and set(labels) != expected:
                if len(draft.choices) not in {0, 4}:
                    draft.mark_ambiguous("incomplete_true_false")
            elif normalized and normalized != {"a", "b", "c", "d"} and len(draft.choices) < 4:
                draft.mark_ambiguous("incomplete_true_false")
            del tf_expected
        elif _looks_like_mcq(draft):
            if set(labels) != {"A", "B", "C", "D"}:
                draft.mark_ambiguous("incomplete_mcq")

    if sequences:
        del seen


def _looks_like_mcq(draft: ParsedQuestionDraft) -> bool:
    if _is_true_false_section(draft.section):
        return False
    if draft.section in _MCQ_SECTIONS or not draft.section:
        return bool(draft.choices) or bool(
            re.search(r"\b(chọn|đáp án|phương án)\b", draft.stem(), re.IGNORECASE)
        )
    return bool(draft.choices)


def _is_true_false_section(section: str) -> bool:
    return section.strip().lower() in _TRUE_FALSE_SECTIONS


def _open_draft(
    current: ParsedQuestionDraft | None,
    drafts: list[ParsedQuestionDraft],
) -> ParsedQuestionDraft | None:
    if current is not None:
        return current
    return drafts[-1] if drafts else None


def _consume_body_line(
    current: ParsedQuestionDraft | None,
    drafts: list[ParsedQuestionDraft],
    line: str,
    block: DocumentBlock,
    section: str,
    assigned: set[UUID],
) -> ParsedQuestionDraft | None:
    if _ITEMIZE_BEGIN.match(line) or _ITEMIZE_END.match(line):
        target = _open_draft(current, drafts)
        if target is None:
            return current
        target.add_block(block)
        assigned.add(block.block_id)
        return target

    item_match = _ITEM_CHOICE.match(line)
    if item_match:
        target = _open_draft(current, drafts)
        if target is None:
            return current
        target.add_block(block)
        assigned.add(block.block_id)
        raw_label = item_match.group(1)
        content = item_match.group(2)
        if _is_true_false_section(section):
            _append_choice(target, raw_label.lower(), content, block)
        else:
            _append_choice(target, raw_label.upper(), content, block)
        return target

    if current is None:
        current = ParsedQuestionDraft(sequence=None, section=section)
        current.mark_ambiguous("missing_question_marker")
        drafts.append(current)

    current.add_block(block)
    assigned.add(block.block_id)

    mcq_match = _MCQ_CHOICE.match(line)
    if mcq_match and not _is_true_false_section(section):
        _append_choice(current, mcq_match.group(1), mcq_match.group(2), block)
        return current

    tf_match = _TF_PART.match(line)
    if tf_match and _is_true_false_section(section):
        _append_choice(current, tf_match.group(1), tf_match.group(2), block)
        return current

    if current.choices:
        current.choices[-1] = QuestionChoice(
            label=current.choices[-1].label,
            content=_join_content(current.choices[-1].content, line),
            source_block_ids=_merge_ids(
                current.choices[-1].source_block_ids, block.block_id
            ),
        )
        return current

    current.stem_parts.append(line)
    return current


def _expand_itemize_tokens(line: str) -> list[str]:
    if not line:
        return []
    expanded = (
        line.replace(r"\begin{itemize}", "\n\\begin{itemize}\n")
        .replace(r"\end{itemize}", "\n\\end{itemize}\n")
        .replace(r"\item[", "\n\\item[")
    )
    return [part.strip() for part in expanded.split("\n") if part.strip()]


def _append_choice(
    draft: ParsedQuestionDraft,
    label: str,
    content: str,
    block: DocumentBlock,
) -> None:
    if any(choice.label.upper() == label.upper() for choice in draft.choices):
        return
    draft.choices.append(
        QuestionChoice(
            label=label,
            content=content.strip() or "[empty]",
            source_block_ids=[block.block_id],
        )
    )


def _block_lines(block: DocumentBlock) -> list[str]:
    text = (block.text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return []
    # Split glued "Câu N" markers that appear mid-block.
    pieces: list[str] = []
    last = 0
    for match in _INLINE_QUESTION.finditer(text):
        if match.start() == 0:
            continue
        if last < match.start():
            pieces.append(text[last : match.start()])
        last = match.start()
    pieces.append(text[last:])
    lines: list[str] = []
    for piece in pieces:
        lines.extend(piece.split("\n"))
    return lines


def _block_is_low_confidence(block: DocumentBlock) -> bool:
    confidences = [
        candidate.confidence
        for candidate in block.candidates
        if candidate.confidence is not None
    ]
    if not confidences:
        return False
    return max(confidences) < _CONFIDENCE_THRESHOLD


def _visual_markdown(block: DocumentBlock) -> str:
    text = (block.text or "").strip()
    if text:
        return text
    filename = block.metadata.get("figure_filename")
    if block.block_type is BlockType.IMAGE and isinstance(filename, str) and filename:
        return markdown_image(filename)
    return ""


def _is_gfm_table_row(part: str) -> bool:
    return part.strip().startswith("|")


def _join_stem_parts(parts: list[str]) -> str:
    cleaned = [part.strip() for part in parts if part.strip()]
    if not cleaned:
        return ""
    result = cleaned[0]
    for part in cleaned[1:]:
        last_line = result.rsplit("\n", 1)[-1]
        if _is_gfm_table_row(last_line) and _is_gfm_table_row(part):
            result = f"{result}\n{part}"
        elif needs_stem_newline(result) or needs_stem_newline(part):
            result = f"{result}\n\n{part}"
        else:
            result = f"{result} {part}"
    return result


def _join_content(existing: str, extra: str) -> str:
    extra = extra.strip()
    if not extra:
        return existing
    if existing in {"", "[empty]"}:
        return extra
    return f"{existing} {extra}"


def _merge_ids(existing: list[UUID], block_id: UUID) -> list[UUID]:
    if block_id in existing:
        return existing
    return [*existing, block_id]
