"""Post-validation rules for structured exam questions."""

import re
from typing import Protocol
from uuid import UUID

from app.schemas.exam_imports import (
    BlockType,
    BoundingBox,
    DocumentBlock,
    ReviewIssue,
    ReviewIssueType,
    RiskSeverity,
    StructuredQuestion,
)
from app.services.exam_import.question_merge import question_section_label


class PostValidationRule(Protocol):
    """Protocol for post-validation rules executing after structure resolution."""

    def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        """Validate questions against document blocks and return detected issues."""
        ...


class QuestionSequenceRule:
    """Validates question sequence continuity, detecting missing, duplicate, or disordered numbers."""

    def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        """Validate question sequence rule constraints."""
        issues: list[ReviewIssue] = []
        if not questions:
            return issues

        seen_sequences: dict[tuple[str, int], list[StructuredQuestion]] = {}
        ordered_by_section: dict[str, list[int]] = {}

        for q in questions:
            if q.sequence is None:
                continue
            section = question_section_label(q)
            key = (section, q.sequence)
            seen_sequences.setdefault(key, []).append(q)
            ordered_by_section.setdefault(section, []).append(q.sequence)

        # 1. Check for duplicates within the same section
        for (section, seq), q_list in seen_sequences.items():
            if len(q_list) > 1:
                for q in q_list:
                    page_num, block_id, bbox = self._find_primary_location(q, blocks)
                    label = f"{section} " if section else ""
                    issues.append(
                        ReviewIssue(
                            page_number=page_num,
                            block_id=block_id,
                            bbox=bbox,
                            issue_type=ReviewIssueType.QUESTION_SEQUENCE_WARNING,
                            severity=RiskSeverity.HIGH,
                            message=f"Duplicate question sequence number: {label}Câu {seq}",
                            metadata={
                                "sequence": seq,
                                "section": section or None,
                                "question_id": str(q.question_id),
                                "reason": "duplicate_sequence",
                            },
                        )
                    )

        # 2. Check for missing sequence numbers (gaps) within each section
        for section, sequences in ordered_by_section.items():
            unique_seqs = sorted(set(sequences))
            if not unique_seqs:
                continue
            min_seq = unique_seqs[0]
            max_seq = unique_seqs[-1]
            missing_seqs = set(range(min_seq, max_seq + 1)) - set(unique_seqs)

            for missing_seq in sorted(missing_seqs):
                ref_seq = (
                    missing_seq - 1
                    if (section, missing_seq - 1) in seen_sequences
                    else min_seq
                )
                ref_q = seen_sequences[(section, ref_seq)][0]
                page_num, block_id, bbox = self._find_primary_location(ref_q, blocks)
                label = f"{section} " if section else ""
                issues.append(
                    ReviewIssue(
                        page_number=page_num,
                        block_id=block_id,
                        bbox=bbox,
                        issue_type=ReviewIssueType.QUESTION_SEQUENCE_WARNING,
                        severity=RiskSeverity.MEDIUM,
                        message=(
                            f"Missing question sequence number in series: "
                            f"{label}Câu {missing_seq} is missing between "
                            f"Câu {min_seq} and Câu {max_seq}"
                        ),
                        metadata={
                            "missing_sequence": missing_seq,
                            "section": section or None,
                            "reason": "gap_in_sequence",
                        },
                    )
                )

        return issues

    @staticmethod
    def _find_primary_location(
        question: StructuredQuestion,
        blocks: list[DocumentBlock],
    ) -> tuple[int, UUID | None, BoundingBox | None]:
        if question.source_block_ids:
            first_id = question.source_block_ids[0]
            for b in blocks:
                if b.block_id == first_id:
                    return b.page_number, b.block_id, b.bbox
        if blocks:
            return blocks[0].page_number, blocks[0].block_id, blocks[0].bbox
        return 1, None, None


class MissingChoiceRule:
    """Detects multiple choice questions whose option content is empty.

    2–8 option MCQs and True/False label sets are valid; missing C/D is not flagged.
    """

    TRUE_FALSE_LABELS = {"Đ", "S", "TRUE", "FALSE", "T", "F"}

    def __init__(self, standard_labels: tuple[str, ...] = ("A", "B", "C", "D")) -> None:
        self._standard_labels = standard_labels

    def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        """Validate missing choice rule constraints."""
        issues: list[ReviewIssue] = []

        for q in questions:
            if not q.choices:
                # Essay/constructed-response questions without choices are valid
                continue

            page_num, block_id, bbox = self._find_primary_location(q, blocks)

            for c in q.choices:
                if not (c.content or "").strip():
                    choice_loc = self._find_choice_location(c.source_block_ids, blocks)
                    issues.append(
                        ReviewIssue(
                            page_number=choice_loc[0] or page_num,
                            block_id=choice_loc[1] or block_id,
                            bbox=choice_loc[2] or bbox,
                            issue_type=ReviewIssueType.MISSING_CHOICE,
                            severity=RiskSeverity.HIGH,
                            message=f"Choice '{c.label}' in question has empty content",
                            metadata={
                                "question_id": str(q.question_id),
                                "choice_label": c.label,
                            },
                        )
                    )

        return issues

    @staticmethod
    def _find_primary_location(
        question: StructuredQuestion,
        blocks: list[DocumentBlock],
    ) -> tuple[int, UUID | None, BoundingBox | None]:
        if question.source_block_ids:
            first_id = question.source_block_ids[0]
            for b in blocks:
                if b.block_id == first_id:
                    return b.page_number, b.block_id, b.bbox
        if blocks:
            return blocks[0].page_number, blocks[0].block_id, blocks[0].bbox
        return 1, None, None

    @staticmethod
    def _find_choice_location(
        source_block_ids: list[UUID],
        blocks: list[DocumentBlock],
    ) -> tuple[int | None, UUID | None, BoundingBox | None]:
        if source_block_ids:
            target_id = source_block_ids[0]
            for b in blocks:
                if b.block_id == target_id:
                    return b.page_number, b.block_id, b.bbox
        return None, None, None


class MissingFigureRule:
    """Detects references to figures, tables, or graphs in the question stem when no image/table block is linked."""

    FIGURE_PATTERNS = [
        re.compile(r"hình\s+(?:vẽ|ảnh|dưới|bên|sau|trên|\d+)", re.IGNORECASE),
        re.compile(
            r"bảng\s+(?:biến\s+thiên|số\s+liệu|dưới|bên|sau|trên|\d+)", re.IGNORECASE
        ),
        re.compile(r"đồ\s+thị\s+(?:dưới|bên|sau|trên|\d+)", re.IGNORECASE),
        re.compile(r"figure\s+\d+|graph\s+\d+|diagram", re.IGNORECASE),
    ]

    def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        """Validate missing figure rule constraints."""
        issues: list[ReviewIssue] = []
        block_map = {b.block_id: b for b in blocks}

        for q in questions:
            stem_text = q.stem or ""
            has_figure_ref = any(
                pattern.search(stem_text) for pattern in self.FIGURE_PATTERNS
            )

            if not has_figure_ref:
                continue

            # Check if any associated source blocks are image or table
            has_linked_visual = False
            all_source_ids = list(q.source_block_ids)
            for c in q.choices:
                all_source_ids.extend(c.source_block_ids)

            for b_id in all_source_ids:
                b = block_map.get(b_id)
                if b and b.block_type in (BlockType.IMAGE, BlockType.TABLE):
                    has_linked_visual = True
                    break

            if not has_linked_visual:
                page_num, block_id, bbox = self._find_primary_location(q, blocks)
                matched_keywords = [
                    match.group(0)
                    for pattern in self.FIGURE_PATTERNS
                    for match in [pattern.search(stem_text)]
                    if match
                ]
                issues.append(
                    ReviewIssue(
                        page_number=page_num,
                        block_id=block_id,
                        bbox=bbox,
                        issue_type=ReviewIssueType.MISSING_FIGURE,
                        severity=RiskSeverity.HIGH,
                        message=f"Question stem references visual asset ({', '.join(matched_keywords)}) but no image or table block is linked",
                        metadata={
                            "question_id": str(q.question_id),
                            "matched_keywords": matched_keywords,
                        },
                    )
                )

        return issues

    @staticmethod
    def _find_primary_location(
        question: StructuredQuestion,
        blocks: list[DocumentBlock],
    ) -> tuple[int, UUID | None, BoundingBox | None]:
        if question.source_block_ids:
            first_id = question.source_block_ids[0]
            for b in blocks:
                if b.block_id == first_id:
                    return b.page_number, b.block_id, b.bbox
        if blocks:
            return blocks[0].page_number, blocks[0].block_id, blocks[0].bbox
        return 1, None, None


def _question_latex_needs_review(text: str | None) -> bool:
    """True when structured question text, not a raw OCR shard, has broken math."""
    from app.services.exam_import.formula_decision import looks_like_ocr_garbage
    from app.services.exam_import.latex_wellformedness import is_latex_well_formed

    if text is None or not text.strip():
        return False
    return looks_like_ocr_garbage(text) or not is_latex_well_formed(text)


class PostValidationLatexRule:
    """Detects unbalanced math delimiters/environments, tolerating Mathpix layout noise."""

    def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        """Validate post validation latex rule constraints."""
        issues: list[ReviewIssue] = []

        for q in questions:
            page_num, block_id, bbox = self._find_primary_location(q, blocks)

            # Check question stem
            if _question_latex_needs_review(q.stem):
                issues.append(
                    ReviewIssue(
                        page_number=page_num,
                        block_id=block_id,
                        bbox=bbox,
                        issue_type=ReviewIssueType.INVALID_LATEX,
                        severity=RiskSeverity.HIGH,
                        message="Invalid LaTeX syntax or unbalanced delimiters/environments in question stem",
                        metadata={
                            "question_id": str(q.question_id),
                            "target": "stem",
                        },
                    )
                )

            # Check choices
            for c in q.choices:
                if _question_latex_needs_review(c.content):
                    choice_loc = self._find_choice_location(c.source_block_ids, blocks)
                    issues.append(
                        ReviewIssue(
                            page_number=choice_loc[0] or page_num,
                            block_id=choice_loc[1] or block_id,
                            bbox=choice_loc[2] or bbox,
                            issue_type=ReviewIssueType.INVALID_LATEX,
                            severity=RiskSeverity.HIGH,
                            message=f"Invalid LaTeX syntax or unbalanced delimiters/environments in choice {c.label}",
                            metadata={
                                "question_id": str(q.question_id),
                                "target": f"choice_{c.label}",
                            },
                        )
                    )

        return issues

    @classmethod
    def is_latex_well_formed(cls, text: str) -> bool:
        """Backward-compatible wrapper used by unit tests."""
        from app.services.exam_import.latex_wellformedness import (
            is_latex_well_formed as check,
        )

        return check(text)

    @staticmethod
    def _find_primary_location(
        question: StructuredQuestion,
        blocks: list[DocumentBlock],
    ) -> tuple[int, UUID | None, BoundingBox | None]:
        if question.source_block_ids:
            first_id = question.source_block_ids[0]
            for b in blocks:
                if b.block_id == first_id:
                    return b.page_number, b.block_id, b.bbox
        if blocks:
            return blocks[0].page_number, blocks[0].block_id, blocks[0].bbox
        return 1, None, None

    @staticmethod
    def _find_choice_location(
        source_block_ids: list[UUID],
        blocks: list[DocumentBlock],
    ) -> tuple[int | None, UUID | None, BoundingBox | None]:
        if source_block_ids:
            target_id = source_block_ids[0]
            for b in blocks:
                if b.block_id == target_id:
                    return b.page_number, b.block_id, b.bbox
        return None, None, None


class ForbiddenAnswerRule:
    """Flag GPT-invented answers when answer-key extraction is disabled."""

    def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        """Validate forbidden answer rule constraints."""
        del blocks
        issues: list[ReviewIssue] = []
        for question in questions:
            if question.answer is None or not str(question.answer).strip():
                continue
            page_number = 1
            block_id = (
                question.source_block_ids[0] if question.source_block_ids else None
            )
            issues.append(
                ReviewIssue(
                    page_number=page_number,
                    block_id=block_id,
                    issue_type=ReviewIssueType.STRUCTURE_ANOMALY,
                    severity=RiskSeverity.HIGH,
                    message="Question answer must be empty because GPT must not solve the exam.",
                    metadata={
                        "question_id": str(question.question_id),
                        "reason": "forbidden_answer_extraction",
                    },
                )
            )
        return issues


class FormulaPlaceholderRule:
    """Flags stems/choices that still contain formula placeholders after structure resolve."""

    PLACEHOLDER_RE = re.compile(r"(:formula:|\[formula\])", re.IGNORECASE)

    def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        """Validate formula placeholder rule constraints."""
        issues: list[ReviewIssue] = []
        for question in questions:
            page_num, block_id, bbox = self._find_primary_location(question, blocks)
            targets: list[tuple[str, str]] = [("stem", question.stem or "")]
            for choice in question.choices:
                targets.append((f"choice_{choice.label}", choice.content or ""))
            for target, text in targets:
                if not self.PLACEHOLDER_RE.search(text):
                    continue
                issues.append(
                    ReviewIssue(
                        page_number=page_num,
                        block_id=block_id,
                        bbox=bbox,
                        issue_type=ReviewIssueType.STRUCTURE_ANOMALY,
                        severity=RiskSeverity.HIGH,
                        message=(
                            f"Question {target} still contains formula placeholder "
                            f"(:formula: / [formula])"
                        ),
                        metadata={
                            "question_id": str(question.question_id),
                            "target": target,
                            "reason": "formula_placeholder",
                        },
                    )
                )
        return issues

    @staticmethod
    def _find_primary_location(
        question: StructuredQuestion,
        blocks: list[DocumentBlock],
    ) -> tuple[int, UUID | None, BoundingBox | None]:
        if question.source_block_ids:
            first_id = question.source_block_ids[0]
            for block in blocks:
                if block.block_id == first_id:
                    return block.page_number, block.block_id, block.bbox
        if blocks:
            return blocks[0].page_number, blocks[0].block_id, blocks[0].bbox
        return 1, None, None


class QuestionMarkerCountRule:
    """Warn when resolved question count diverges from Câu/Question markers in text."""

    MARKER_RE = re.compile(
        r"(?:^|[\s\.\,\;\:\(\[\{])(?:Câu|Question|Bài)\s*(\d+)\b",
        re.IGNORECASE,
    )

    def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        """Validate question marker count rule constraints."""
        marker_numbers: list[int] = []
        for block in blocks:
            if block.block_type != BlockType.TEXT:
                continue
            text = block.text or ""
            for match in self.MARKER_RE.finditer(f" {text}"):
                marker_numbers.append(int(match.group(1)))

        expected = len(marker_numbers)
        actual = len(questions)
        if expected == 0:
            return []

        delta = abs(actual - expected)
        relative = delta / expected
        if delta < 3 and relative <= 0.30:
            return []

        page_num = blocks[0].page_number if blocks else 1
        block_id = blocks[0].block_id if blocks else None
        bbox = blocks[0].bbox if blocks else None
        return [
            ReviewIssue(
                page_number=page_num,
                block_id=block_id,
                bbox=bbox,
                issue_type=ReviewIssueType.QUESTION_SEQUENCE_WARNING,
                severity=RiskSeverity.HIGH,
                message=(
                    f"Resolved question count ({actual}) diverges from text markers "
                    f"({expected})"
                ),
                metadata={
                    "expected_from_markers": expected,
                    "actual": actual,
                    "marker_numbers": sorted(set(marker_numbers)),
                    "reason": "marker_count_mismatch",
                },
            )
        ]


def statement_needs_review(content: str) -> bool:
    """True when a đúng/sai claim is empty, a placeholder, or starts mid-sentence."""
    text = (content or "").strip()
    if text in {"", "…", "-", "–", "—"}:
        return True
    return text.startswith(("-", "–", "—"))


class TruncatedStatementRule:
    """Flag đúng/sai items whose claims are missing or cut off."""

    def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        """Validate truncated statement rule constraints."""
        issues: list[ReviewIssue] = []
        for question in questions:
            if question.question_type != "true_false":
                continue
            page_num, block_id, bbox = self._find_primary_location(question, blocks)
            if len(question.statements) < 2:
                issues.append(
                    ReviewIssue(
                        page_number=page_num,
                        block_id=block_id,
                        bbox=bbox,
                        issue_type=ReviewIssueType.STRUCTURE_ANOMALY,
                        severity=RiskSeverity.HIGH,
                        message="True/false question is missing its statements.",
                        metadata={
                            "question_id": str(question.question_id),
                            "reason": "missing_statements",
                        },
                    )
                )
            seen: set[str] = set()
            for statement in question.statements:
                label = statement.id.strip().lower()
                if (
                    not label
                    or label in seen
                    or statement_needs_review(statement.content)
                ):
                    issues.append(
                        ReviewIssue(
                            page_number=page_num,
                            block_id=block_id,
                            bbox=bbox,
                            issue_type=ReviewIssueType.STRUCTURE_ANOMALY,
                            severity=RiskSeverity.MEDIUM,
                            message=f"Statement '{statement.id}' is truncated or missing a label.",
                            metadata={
                                "question_id": str(question.question_id),
                                "statement_id": statement.id,
                                "reason": "truncated_statement",
                            },
                        )
                    )
                seen.add(label)
        return issues

    @staticmethod
    def _find_primary_location(
        question: StructuredQuestion,
        blocks: list[DocumentBlock],
    ) -> tuple[int, UUID | None, BoundingBox | None]:
        if question.source_block_ids:
            first_id = question.source_block_ids[0]
            for block in blocks:
                if block.block_id == first_id:
                    return block.page_number, block.block_id, block.bbox
        if blocks:
            return blocks[0].page_number, blocks[0].block_id, blocks[0].bbox
        return 1, None, None


def get_default_post_validation_rules(
    *,
    allow_answer_extraction: bool = False,
) -> tuple[PostValidationRule, ...]:
    """Construct the standard tuple of post-validation rules."""
    rules: list[PostValidationRule] = [
        QuestionSequenceRule(),
        MissingChoiceRule(),
        MissingFigureRule(),
        PostValidationLatexRule(),
        FormulaPlaceholderRule(),
        QuestionMarkerCountRule(),
        TruncatedStatementRule(),
    ]
    if not allow_answer_extraction:
        rules.append(ForbiddenAnswerRule())
    return tuple(rules)
