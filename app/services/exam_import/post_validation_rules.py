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
        issues: list[ReviewIssue] = []
        if not questions:
            return issues

        seen_sequences: dict[int, list[StructuredQuestion]] = {}
        ordered_sequences: list[int] = []

        for q in questions:
            if q.sequence is not None:
                seen_sequences.setdefault(q.sequence, []).append(q)
                ordered_sequences.append(q.sequence)

        # 1. Check for duplicates
        for seq, q_list in seen_sequences.items():
            if len(q_list) > 1:
                for q in q_list:
                    page_num, block_id, bbox = self._find_primary_location(q, blocks)
                    issues.append(
                        ReviewIssue(
                            page_number=page_num,
                            block_id=block_id,
                            bbox=bbox,
                            issue_type=ReviewIssueType.QUESTION_SEQUENCE_WARNING,
                            severity=RiskSeverity.HIGH,
                            message=f"Duplicate question sequence number: Câu {seq}",
                            metadata={
                                "sequence": seq,
                                "question_id": str(q.question_id),
                                "reason": "duplicate_sequence",
                            },
                        )
                    )

        # 2. Check for missing sequence numbers (gaps)
        if ordered_sequences:
            unique_seqs = sorted(seen_sequences.keys())
            min_seq = unique_seqs[0]
            max_seq = unique_seqs[-1]
            missing_seqs = set(range(min_seq, max_seq + 1)) - set(unique_seqs)

            for missing_seq in sorted(missing_seqs):
                # Attach to location of preceding or succeeding question
                ref_seq = (
                    missing_seq - 1 if (missing_seq - 1) in seen_sequences else min_seq
                )
                ref_q = seen_sequences[ref_seq][0]
                page_num, block_id, bbox = self._find_primary_location(ref_q, blocks)
                issues.append(
                    ReviewIssue(
                        page_number=page_num,
                        block_id=block_id,
                        bbox=bbox,
                        issue_type=ReviewIssueType.QUESTION_SEQUENCE_WARNING,
                        severity=RiskSeverity.MEDIUM,
                        message=f"Missing question sequence number in series: Câu {missing_seq} is missing between Câu {min_seq} and Câu {max_seq}",
                        metadata={
                            "missing_sequence": missing_seq,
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
    """Detects multiple choice questions missing expected choices or labels (e.g. A, B, C, D).

    Supports standard multiple-choice sets (e.g., A-D) or custom option sets (e.g. True/False).
    """

    TRUE_FALSE_LABELS = {"Đ", "S", "TRUE", "FALSE", "T", "F"}

    def __init__(self, standard_labels: tuple[str, ...] = ("A", "B", "C", "D")) -> None:
        self._standard_labels = standard_labels

    def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        issues: list[ReviewIssue] = []

        for q in questions:
            if not q.choices:
                # Essay/constructed-response questions without choices are valid
                continue

            page_num, block_id, bbox = self._find_primary_location(q, blocks)
            raw_labels = [c.label.strip().rstrip(".") for c in q.choices]
            labels = [lbl.upper() for lbl in raw_labels]

            # Check for empty choice content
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

            # Skip standard A-D check if choices are True/False or Roman numerals
            if set(labels).issubset(self.TRUE_FALSE_LABELS):
                continue

            # If question has a subset of standard A, B, C, D (e.g. 2 or 3 choices), flag missing options
            if 0 < len(labels) < len(self._standard_labels):
                if any(lbl in self._standard_labels for lbl in labels):
                    missing_labels = [
                        lbl for lbl in self._standard_labels if lbl not in labels
                    ]
                    issues.append(
                        ReviewIssue(
                            page_number=page_num,
                            block_id=block_id,
                            bbox=bbox,
                            issue_type=ReviewIssueType.MISSING_CHOICE,
                            severity=RiskSeverity.MEDIUM,
                            message=f"Multiple choice question appears incomplete: found choices ({', '.join(labels)}), missing ({', '.join(missing_labels)})",
                            metadata={
                                "question_id": str(q.question_id),
                                "existing_labels": labels,
                                "missing_labels": missing_labels,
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
        re.compile(r"đồ\s+thị\s+(?:dưới|bên|sau|trên|hàm\s+số|\d+)", re.IGNORECASE),
        re.compile(r"figure\s+\d+|graph\s+\d+|diagram", re.IGNORECASE),
    ]

    def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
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


class PostValidationLatexRule:
    """Detects unbalanced brackets, braces, delimiters, and LaTeX environments (e.g. \\begin{matrix})."""

    ENV_PATTERN = re.compile(r"\\(begin|end)\{([a-zA-Z0-9*]+)\}")

    def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        issues: list[ReviewIssue] = []

        for q in questions:
            page_num, block_id, bbox = self._find_primary_location(q, blocks)

            # Check question stem
            if q.stem and not self.is_latex_well_formed(q.stem):
                issues.append(
                    ReviewIssue(
                        page_number=page_num,
                        block_id=block_id,
                        bbox=bbox,
                        issue_type=ReviewIssueType.INVALID_LATEX,
                        severity=RiskSeverity.HIGH,
                        message=f"Invalid LaTeX syntax or unbalanced delimiters/environments in question stem: {q.stem}",
                        metadata={
                            "question_id": str(q.question_id),
                            "target": "stem",
                        },
                    )
                )

            # Check choices
            for c in q.choices:
                if c.content and not self.is_latex_well_formed(c.content):
                    choice_loc = self._find_choice_location(c.source_block_ids, blocks)
                    issues.append(
                        ReviewIssue(
                            page_number=choice_loc[0] or page_num,
                            block_id=choice_loc[1] or block_id,
                            bbox=choice_loc[2] or bbox,
                            issue_type=ReviewIssueType.INVALID_LATEX,
                            severity=RiskSeverity.HIGH,
                            message=f"Invalid LaTeX syntax or unbalanced delimiters/environments in choice {c.label}: {c.content}",
                            metadata={
                                "question_id": str(q.question_id),
                                "target": f"choice_{c.label}",
                            },
                        )
                    )

        return issues

    @classmethod
    def is_latex_well_formed(cls, text: str) -> bool:
        """Check whether LaTeX delimiters ({}, [], ()), math $, and \\begin/\\end environments are balanced."""
        # 1. Validate \begin{env} and \end{env} pairing
        env_stack: list[str] = []
        for match in cls.ENV_PATTERN.finditer(text):
            tag_type, env_name = match.groups()
            if tag_type == "begin":
                env_stack.append(env_name)
            elif tag_type == "end":
                if not env_stack or env_stack.pop() != env_name:
                    return False
        if env_stack:
            return False

        # 2. Validate bracket pairs and dollar delimiters
        stack: list[str] = []
        pairs = {"{": "}", "[": "]", "(": ")"}
        in_escape = False
        dollar_count = 0

        for char in text:
            if in_escape:
                in_escape = False
                continue

            if char == "\\":
                in_escape = True
                continue

            if char == "$":
                dollar_count += 1
                continue

            if char in pairs:
                stack.append(char)
            elif char in pairs.values():
                if not stack:
                    return False
                top = stack.pop()
                if pairs[top] != char:
                    return False

        return not stack and (dollar_count % 2 == 0)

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
        del blocks
        issues: list[ReviewIssue] = []
        for question in questions:
            if question.answer is None or not str(question.answer).strip():
                continue
            page_number = 1
            block_id = question.source_block_ids[0] if question.source_block_ids else None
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
        marker_numbers: set[int] = set()
        for block in blocks:
            if block.block_type != BlockType.TEXT:
                continue
            text = block.text or ""
            for match in self.MARKER_RE.finditer(f" {text}"):
                marker_numbers.add(int(match.group(1)))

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
                    "marker_numbers": sorted(marker_numbers),
                    "reason": "marker_count_mismatch",
                },
            )
        ]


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
    ]
    if not allow_answer_extraction:
        rules.append(ForbiddenAnswerRule())
    return tuple(rules)
