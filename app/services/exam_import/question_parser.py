"""Deterministic exam question parser for Vietnamese high-school papers."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from app.schemas.exam_imports import (
    BlockType,
    DocumentBlock,
    QuestionChoice,
    QuestionStatement,
    StructuredQuestion,
)
from app.services.exam_import.markdown_math import (
    first_markdown_image_filename,
    is_stem_list_line,
    markdown_image,
    needs_stem_newline,
    normalize_math_delimiters_outside_tables,
    normalize_mathpix_list_markup,
)
from app.services.exam_import.question_classifier import (
    InternalQuestionKind,
    classify_cut_question,
    public_question_type,
)

_QUESTION_MARKER = re.compile(
    r"^(?:câu|question|bài)\s+(\d+)\s*[.:)\-]?\s*(.*)$",
    re.IGNORECASE,
)
_PHAN_SECTION = re.compile(
    r"^(phần)\s+([ivxlcdm]+|[a-h]|\d+)\s*[.:)\-]?\s*(.*)$",
    re.IGNORECASE,
)
_PART_SECTION = re.compile(
    r"^(part|section)\s+([ivxlcdm]+|\d+)\s*[.:)\-]?\s*(.*)$",
    re.IGNORECASE,
)
_LETTER_HEADING = re.compile(
    r"^((?:[ivxlcdm]+)|[A-Ha-h]|\d+)\.\s+(.+)$",
)
_NUMBERED_Q = re.compile(r"^(\d+)\s*[./)]\s*(.*)$")
_STEP_PREFIX = re.compile(r"^(?:bước|step|ý)\s+", re.IGNORECASE)
_MCQ_CHOICE = re.compile(r"^([A-H])[\.)]\s*(.*)$")
_PAREN_SUB = re.compile(r"^\(([a-h])\)\s*(.*)$")
_LETTER_SUB = re.compile(r"^([a-h])[\)\.]\s*(.*)$")
_ITEM_BRACKET = re.compile(r"^\\item\[([^\]]+)\]\s*(.*)$")
_ITEM_INNER_PAREN = re.compile(r"^\(([A-Ha-h])\)$")
_ITEM_INNER_LETTER = re.compile(r"^([A-Ha-h])\.?$")
_ITEM_INNER_CLOSED = re.compile(r"^([A-Ha-h])\)$")
_ITEM_BULLETS = frozenset({"-", "–", "—", "*", "•"})
_ITEMIZE_BEGIN = re.compile(r"^\\begin\{itemize\}", re.IGNORECASE)
_ITEMIZE_END = re.compile(r"^\\end\{itemize\}", re.IGNORECASE)
_INLINE_QUESTION = re.compile(
    r"(?:câu|question|bài)\s+(\d+)\s*[.:)\-]",
    re.IGNORECASE,
)
_QUESTION_REFS = re.compile(
    r"(?i)(?:các\s+)?(?:câu|question|bài)\s+(\d+)"
    r"(?:\s*(?:–|-|−|và|,|/|đến)\s*(?:(?:câu|question|bài)\s*)?(\d+))+"
)
_SHARED_INTENT = re.compile(
    r"(?i)("
    r"sử dụng|dựa vào|dựa trên|căn cứ|"
    r"thông tin|dữ kiện|bảng|đoạn|hình|sơ đồ|"
    r"trả lời|cho các câu|dùng cho"
    r")"
)
_MAX_REF_SPAN = 8
_STEM_START = re.compile(
    r"^(cho |tính|chứng minh|biện luận|tìm |vẽ )",
    re.IGNORECASE,
)

_CONFIDENCE_THRESHOLD = 0.7
_CONTINUATION_SUBTYPES = frozenset({"continues_line_space", "continues_line_newline"})
_MCQ_LABELS = frozenset("ABCDEFGH")
_SHORT_LIST_MAX_LEN = 16

_TYPE_PHRASES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"true\s*(?:or|/|-)?\s*false", re.IGNORECASE), "true_false"),
    (re.compile(r"đúng\s*(?:hoặc|/|–|-|−)?\s*sai", re.IGNORECASE), "true_false"),
    (re.compile(r"multiple\s+choice", re.IGNORECASE), "mcq"),
    (re.compile(r"trắc nghiệm|trac nghiem", re.IGNORECASE), "mcq"),
    (re.compile(r"short\s+answer", re.IGNORECASE), "short_answer"),
    (re.compile(r"trả lời ngắn|tra loi ngan", re.IGNORECASE), "short_answer"),
    (re.compile(r"\bessay\b", re.IGNORECASE), "essay"),
    (re.compile(r"tự luận|tu luan", re.IGNORECASE), "essay"),
)
_PURPOSE_PHRASES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"vận dụng cao|van dung cao", re.IGNORECASE), "van_dung_cao"),
    (re.compile(r"vận dụng|van dung", re.IGNORECASE), "van_dung"),
    (re.compile(r"nhận biết|nhan biet", re.IGNORECASE), "nhan_biet"),
    (re.compile(r"thông hiểu|thong hieu", re.IGNORECASE), "thong_hieu"),
)
_LATEX_SECTION = re.compile(
    r"^\\(?:sub)*section\*?\{(?P<body>.*?)\}?\s*$",
    re.IGNORECASE | re.DOTALL,
)
_LATEX_SECTION_OPEN = re.compile(
    r"^\\(?:sub)*section\*?\{(?P<body>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_SECTION_INSTRUCTION = re.compile(
    r"(?i)("
    r"thí sinh chỉ chọn|"
    r"chỉ chọn một phương án|"
    r"trong mỗi ý\s*a\s*[).]|"
    r"thí sinh chọn đúng hoặc sai|"
    r"thí sinh (?:trả lời|làm) từ câu|"
    r"thí sinh không được sử dụng|"
    r"không được sử dụng tài liệu|"
    r"cán bộ coi thi không giải thích"
    r")"
)
_EXAM_END = re.compile(r"(?i)(?:^|\n)\s*hết\b")
_CONTEXTUAL_CAU = re.compile(r"(?i)(?:cho|từ|và|đến|tới|sau|các|trả lời|cho câu)\s+$")
_RANGE_BEFORE_CAU = re.compile(r"(?:\d+)\s*[–\-−]\s*$")
_SHARED_PREFIX = re.compile(
    r"(?i)(?:các câu|trả lời|cho câu|sử dụng|dựa vào|dựa trên|căn cứ)\s.{0,60}$"
)

OpenKind = Literal["text", "sub", "choice"]


@dataclass
class _PendingShared:
    sequences: set[int] = field(default_factory=set)
    texts: list[str] = field(default_factory=list)
    source_block_ids: list[UUID] = field(default_factory=list)
    applied: set[int] = field(default_factory=set)

    def add_line(self, text: str, block: DocumentBlock) -> None:
        if text.strip():
            self.texts.append(text.strip())
        if block.block_id not in self.source_block_ids:
            self.source_block_ids.append(block.block_id)


@dataclass(frozen=True, slots=True)
class HeadingCandidate:
    """Represent heading candidate data."""

    label: str
    title: str
    purpose: str | None
    kind: str | None
    remainder: str = ""


@dataclass
class _Event:
    kind: Literal["visual", "line"]
    block: DocumentBlock
    text: str


@dataclass
class MarkerCandidate:
    """Represent marker candidate data."""

    label: str
    content: str
    source_block_ids: list[UUID] = field(default_factory=list)


@dataclass
class BodyPart:
    """Represent body part data."""

    kind: Literal["text", "sub"]
    text: str = ""
    label: str = ""
    source_block_ids: list[UUID] = field(default_factory=list)


@dataclass
class ParsedQuestionDraft:
    """Represent parsed question draft data."""

    sequence: int | None
    body: list[BodyPart] = field(default_factory=list)
    choice_candidates: list[MarkerCandidate] = field(default_factory=list)
    source_block_ids: list[UUID] = field(default_factory=list)
    ambiguous: bool = False
    reasons: list[str] = field(default_factory=list)
    section_label: str = ""
    section_title: str = ""
    section_purpose: str | None = None
    section_kind: str | None = None
    page_numbers: list[int] = field(default_factory=list)
    last_kind: OpenKind = "text"
    question_type: Literal["mcq", "essay", "true_false"] | None = None
    choices: list[QuestionChoice] = field(default_factory=list)
    statements: list[QuestionStatement] = field(default_factory=list)
    has_list_item: bool = False
    has_multiple_choice_parent: bool = False

    def add_block(self, block: DocumentBlock) -> None:
        """Append a source block to the current parsed question."""
        if block.block_id not in self.source_block_ids:
            self.source_block_ids.append(block.block_id)
        if block.page_number not in self.page_numbers:
            self.page_numbers.append(block.page_number)
        if _block_is_low_confidence(block):
            self.mark_ambiguous("low_confidence")
        mathpix_type = str(block.metadata.get("mathpix_type") or "").strip().lower()
        if mathpix_type == "list_item":
            self.has_list_item = True
        parent_type = (
            str(block.metadata.get("parent_mathpix_type") or "").strip().lower()
        )
        if parent_type == "multiple_choice_block":
            self.has_multiple_choice_parent = True

    def mark_ambiguous(self, reason: str) -> None:
        """Record why the parsed question is ambiguous."""
        self.ambiguous = True
        if reason not in self.reasons:
            self.reasons.append(reason)

    def stem(self) -> str:
        """Assemble the question stem from parsed body parts."""
        return _join_stem_parts([part.text for part in self.body if part.text.strip()])

    def to_structured(self) -> StructuredQuestion | None:
        """Convert the draft into the structured question schema."""
        stem = normalize_math_delimiters_outside_tables(
            normalize_mathpix_list_markup(self.stem())
        )
        stem = _strip_trailing_exam_chrome(stem)
        if not stem or not self.source_block_ids or is_exam_chrome_stem(stem):
            return None
        metadata: dict[str, object] = {}
        if self.ambiguous:
            metadata["ambiguous"] = True
            metadata["ambiguous_reasons"] = list(self.reasons)
        if (
            self.section_label
            or self.section_title
            or self.section_purpose
            or self.section_kind
        ):
            metadata["section"] = {
                "label": self.section_label,
                "title": self.section_title,
                "purpose": self.section_purpose,
                "kind": self.section_kind,
            }
        choices = [
            QuestionChoice(
                label=choice.label,
                content=normalize_math_delimiters_outside_tables(
                    normalize_mathpix_list_markup(choice.content)
                ),
                source_block_ids=list(choice.source_block_ids),
            )
            for choice in self.choices
        ]
        statements = [
            QuestionStatement(
                id=statement.id,
                content=normalize_math_delimiters_outside_tables(
                    normalize_mathpix_list_markup(statement.content)
                ),
                is_correct=statement.is_correct,
                source_block_ids=list(statement.source_block_ids),
            )
            for statement in self.statements
        ]
        return StructuredQuestion(
            sequence=self.sequence,
            stem=stem,
            choices=choices,
            statements=statements,
            answer=None,
            image=first_markdown_image_filename(stem),
            source_block_ids=list(self.source_block_ids),
            metadata=metadata,
            question_type=self.question_type,
        )


@dataclass(frozen=True, slots=True)
class ParseResult:
    """Represent parse result data."""

    questions: tuple[StructuredQuestion, ...]
    ambiguous_questions: tuple[StructuredQuestion, ...]
    certain_questions: tuple[StructuredQuestion, ...]
    unassigned_block_ids: tuple[UUID, ...]


class DeterministicQuestionParser:
    """Cut each question fully, then classify MCQ / TF / essay / UNKNOWN."""

    def parse(self, blocks: list[DocumentBlock]) -> ParseResult:
        """Parse document blocks into question drafts."""
        events = _events_from_blocks(blocks)
        has_explicit = _has_explicit_question_marker(events)
        drafts: list[ParsedQuestionDraft] = []
        current: ParsedQuestionDraft | None = None
        heading = HeadingCandidate(label="", title="", purpose=None, kind=None)
        assigned: set[UUID] = set()
        pending_visuals: list[DocumentBlock] = []
        pending_shared: _PendingShared | None = None

        index = 0
        while index < len(events):
            event = events[index]
            if event.kind == "visual":
                if current is None:
                    if pending_shared is not None:
                        markdown = _visual_markdown(event.block)
                        pending_shared.add_line(markdown or "", event.block)
                        assigned.add(event.block.block_id)
                    else:
                        pending_visuals.append(event.block)
                else:
                    _attach_visual(current, event.block)
                    assigned.add(event.block.block_id)
                index += 1
                continue

            line = event.text
            if not line:
                assigned.add(event.block.block_id)
                if current is not None:
                    current.add_block(event.block)
                elif pending_shared is not None:
                    pending_shared.add_line("", event.block)
                index += 1
                continue

            heading_match = _match_heading(line)
            if heading_match is not None:
                heading = heading_match
                current = None
                pending_shared = None
                assigned.add(event.block.block_id)
                remainder = heading_match.remainder
                shared = _begin_shared_context(remainder, event.block)
                if shared is not None:
                    pending_shared = shared
                elif remainder and not is_exam_chrome_stem(remainder):
                    current = _start_question_from_text(
                        drafts,
                        remainder,
                        event.block,
                        heading,
                        assigned,
                        pending_visuals,
                    )
                    pending_shared = _apply_and_consume_shared(current, pending_shared)
                else:
                    heading = _heading_with_chrome_kind(heading, remainder)
                index += 1
                continue

            if not _QUESTION_MARKER.match(line):
                body_line, shared_header = _split_shared_context(line)
                if shared_header:
                    if body_line and current is not None:
                        _consume_body_line(current, body_line, event.block, assigned)
                    current = None
                    pending_shared = _begin_shared_context(shared_header, event.block)
                    assigned.add(event.block.block_id)
                    index += 1
                    continue

            body_line, ended = _split_exam_end(line)
            if ended:
                if body_line and current is not None:
                    _consume_body_line(current, body_line, event.block, assigned)
                current = None
                assigned.add(event.block.block_id)
                index += 1
                continue

            if is_exam_chrome_stem(line):
                shared = _begin_shared_context(line, event.block)
                heading = _heading_with_chrome_kind(heading, line)
                current = None
                if shared is not None:
                    pending_shared = shared
                assigned.add(event.block.block_id)
                index += 1
                continue

            question_match = _QUESTION_MARKER.match(line)
            if question_match:
                current, pending_shared = _open_question_peeling_chrome(
                    drafts,
                    int(question_match.group(1)),
                    question_match.group(2).strip(),
                    event.block,
                    heading,
                    assigned,
                    pending_visuals,
                    pending_shared,
                )
                index += 1
                continue

            collecting_shared = current is None and pending_shared is not None
            if not collecting_shared and _should_confirm_numbered(
                events, index, has_explicit
            ):
                numbered = _NUMBERED_Q.match(line)
                if numbered is not None:
                    current, pending_shared = _open_question_peeling_chrome(
                        drafts,
                        int(numbered.group(1)),
                        numbered.group(2).strip(),
                        event.block,
                        heading,
                        assigned,
                        pending_visuals,
                        pending_shared,
                    )
                    index += 1
                    continue

            if current is None:
                if pending_shared is not None and not _is_orphan_marker(line):
                    pending_shared.add_line(line, event.block)
                    assigned.add(event.block.block_id)
                    index += 1
                    continue
                if _is_orphan_marker(line) or _NUMBERED_Q.match(line):
                    index += 1
                    continue
                assigned.add(event.block.block_id)
                index += 1
                continue

            _consume_body_line(current, line, event.block, assigned)
            index += 1

        _finalize_drafts(drafts)
        questions = tuple(
            question
            for draft in drafts
            if (question := draft.to_structured()) is not None
        )
        ambiguous = tuple(
            question for question in questions if question.metadata.get("ambiguous")
        )
        certain = tuple(
            question for question in questions if not question.metadata.get("ambiguous")
        )
        pending_ids = {visual.block_id for visual in pending_visuals}
        unassigned = tuple(
            block.block_id
            for block in blocks
            if block.block_id not in assigned and block.block_id not in pending_ids
        )
        unassigned = tuple(
            [
                *unassigned,
                *(
                    visual.block_id
                    for visual in pending_visuals
                    if visual.block_id not in assigned
                ),
            ]
        )
        return ParseResult(
            questions=questions,
            ambiguous_questions=ambiguous,
            certain_questions=certain,
            unassigned_block_ids=unassigned,
        )


def _open_question_peeling_chrome(
    drafts: list[ParsedQuestionDraft],
    sequence: int,
    remainder: str,
    block: DocumentBlock,
    heading: HeadingCandidate,
    assigned: set[UUID],
    pending_visuals: list[DocumentBlock],
    pending_shared: _PendingShared | None,
) -> tuple[ParsedQuestionDraft | None, _PendingShared | None]:
    body, shared_header = _split_shared_context(remainder)
    body, ended = _split_exam_end(body)
    if not body or is_exam_chrome_stem(body):
        assigned.add(block.block_id)
        if shared_header:
            pending_shared = _begin_shared_context(shared_header, block)
        return None, pending_shared
    draft = _open_question(
        drafts,
        sequence,
        body,
        block,
        heading,
        assigned,
        pending_visuals,
    )
    pending_shared = _apply_and_consume_shared(draft, pending_shared)
    if shared_header:
        pending_shared = _begin_shared_context(shared_header, block)
        return None, pending_shared
    if ended:
        return None, pending_shared
    return draft, pending_shared


def _open_question(
    drafts: list[ParsedQuestionDraft],
    sequence: int,
    remainder: str,
    block: DocumentBlock,
    heading: HeadingCandidate,
    assigned: set[UUID],
    pending_visuals: list[DocumentBlock],
) -> ParsedQuestionDraft:
    draft = ParsedQuestionDraft(
        sequence=sequence,
        section_label=heading.label,
        section_title=heading.title,
        section_purpose=heading.purpose,
        section_kind=heading.kind,
    )
    draft.add_block(block)
    drafts.append(draft)
    assigned.add(block.block_id)
    _flush_pending_visuals(draft, pending_visuals, assigned)
    for extra in _expand_itemize_tokens(remainder):
        _consume_body_line(draft, extra, block, assigned)
    return draft


def _start_question_from_text(
    drafts: list[ParsedQuestionDraft],
    remainder: str,
    block: DocumentBlock,
    heading: HeadingCandidate,
    assigned: set[UUID],
    pending_visuals: list[DocumentBlock],
) -> ParsedQuestionDraft | None:
    question_match = _QUESTION_MARKER.match(remainder)
    if question_match:
        return _open_question(
            drafts,
            int(question_match.group(1)),
            question_match.group(2).strip(),
            block,
            heading,
            assigned,
            pending_visuals,
        )
    numbered = _NUMBERED_Q.match(remainder)
    if numbered and not _STEP_PREFIX.match(remainder):
        return _open_question(
            drafts,
            int(numbered.group(1)),
            numbered.group(2).strip(),
            block,
            heading,
            assigned,
            pending_visuals,
        )
    return None


def _events_from_blocks(blocks: list[DocumentBlock]) -> list[_Event]:
    events: list[_Event] = []
    for block in blocks:
        if block.block_type in {BlockType.IMAGE, BlockType.TABLE}:
            events.append(_Event(kind="visual", block=block, text=""))
            continue
        lines = _block_lines(block)
        if not lines:
            events.append(_Event(kind="line", block=block, text=""))
            continue
        for raw_line in lines:
            for line in _expand_itemize_tokens(raw_line.strip()):
                events.append(
                    _Event(kind="line", block=block, text=_normalize_exam_line(line))
                )
    return events


def _has_explicit_question_marker(events: list[_Event]) -> bool:
    return any(
        event.kind == "line" and _QUESTION_MARKER.match(event.text) for event in events
    )


def _heading_semantics(title: str) -> tuple[str | None, str | None]:
    kind: str | None = None
    purpose: str | None = None
    for pattern, value in _TYPE_PHRASES:
        if pattern.search(title):
            kind = value
            break
    for pattern, value in _PURPOSE_PHRASES:
        if pattern.search(title):
            purpose = value
            break
    if kind is None:
        kind = _section_kind_from_chrome(title)
    return kind, purpose


def _is_pure_heading_title(title: str) -> bool:
    leftover = title.strip()
    if not leftover:
        return False
    for pattern, _value in (*_PURPOSE_PHRASES, *_TYPE_PHRASES):
        leftover = pattern.sub(" ", leftover)
    leftover = re.sub(r"[\s.:)\-–−/]+", "", leftover)
    return leftover == ""


def _match_heading(line: str) -> HeadingCandidate | None:
    match = _PHAN_SECTION.match(line)
    if match:
        label = f"{match.group(1).strip()} {match.group(2).strip().upper()}"
        title = match.group(3).strip()
        kind, purpose = _heading_semantics(title)
        remainder = ""
        if title and is_exam_chrome_stem(title):
            kind = kind or _section_kind_from_chrome(title)
            title = ""
            remainder = ""
        elif title and not _is_pure_heading_title(title) and not (kind or purpose):
            remainder = title
            title = ""
            kind, purpose = None, None
        elif title and not _is_pure_heading_title(title) and (kind or purpose):
            remainder = ""
        return HeadingCandidate(
            label=label, title=title, purpose=purpose, kind=kind, remainder=remainder
        )

    match = _PART_SECTION.match(line)
    if match:
        label = f"{match.group(1).strip().title()} {match.group(2).strip().upper()}"
        title = match.group(3).strip()
        kind, purpose = _heading_semantics(title)
        remainder = ""
        if title and is_exam_chrome_stem(title):
            kind = kind or _section_kind_from_chrome(title)
            title = ""
            remainder = ""
        elif title and not _is_pure_heading_title(title) and not (kind or purpose):
            remainder = title
            title = ""
            kind, purpose = None, None
        return HeadingCandidate(
            label=label, title=title, purpose=purpose, kind=kind, remainder=remainder
        )

    match = _LETTER_HEADING.match(line)
    if match:
        title = match.group(2).strip()
        if _is_pure_heading_title(title):
            kind, purpose = _heading_semantics(title)
            token = match.group(1).strip()
            label = token.upper() if token.isalpha() else token
            return HeadingCandidate(
                label=label, title=title, purpose=purpose, kind=kind, remainder=""
            )

    stripped = line.strip()
    if _is_pure_heading_title(stripped):
        kind, purpose = _heading_semantics(stripped)
        return HeadingCandidate(
            label="", title=stripped, purpose=purpose, kind=kind, remainder=""
        )
    return None


def _should_confirm_numbered(
    events: list[_Event],
    index: int,
    has_explicit: bool,
) -> bool:
    if has_explicit:
        return False
    event = events[index]
    if event.kind != "line" or _STEP_PREFIX.match(event.text):
        return False
    match = _NUMBERED_Q.match(event.text)
    if match is None:
        return False
    seq = int(match.group(1))
    rest = match.group(2).strip()
    if _choice_count_until_next_boundary(events, index, seq) >= 2:
        return True
    run = _numbered_run_rests(events, index, seq)
    if len(run) >= 2:
        if all(_is_short_list_item(item) for item in run):
            return False
        return any(_is_long_question_stem(item) for item in run)
    return _is_long_question_stem(rest)


def _choice_count_until_next_boundary(
    events: list[_Event],
    index: int,
    seq: int,
) -> int:
    count = 0
    for event in events[index + 1 :]:
        if event.kind != "line":
            continue
        if _match_heading(event.text) is not None:
            break
        if _QUESTION_MARKER.match(event.text):
            break
        numbered = _NUMBERED_Q.match(event.text)
        if numbered and not _STEP_PREFIX.match(event.text):
            if int(numbered.group(1)) != seq:
                break
            continue
        if _MCQ_CHOICE.match(event.text) and _match_heading(event.text) is None:
            count += 1
    return count


def _numbered_run_rests(events: list[_Event], index: int, seq: int) -> list[str]:
    rests: list[str] = []
    expected = seq
    for event in events[index:]:
        if event.kind != "line":
            continue
        if _match_heading(event.text) is not None or _QUESTION_MARKER.match(event.text):
            break
        numbered = _NUMBERED_Q.match(event.text)
        if (
            numbered
            and not _STEP_PREFIX.match(event.text)
            and int(numbered.group(1)) == expected
        ):
            rests.append(numbered.group(2).strip())
            expected += 1
            continue
        if numbered:
            break
    return rests


def _is_short_list_item(text: str) -> bool:
    return len(text) <= _SHORT_LIST_MAX_LEN and not _STEM_START.match(text)


def _is_long_question_stem(text: str) -> bool:
    if _STEM_START.match(text):
        return True
    return len(text) >= _SHORT_LIST_MAX_LEN


def _finalize_drafts(drafts: list[ParsedQuestionDraft]) -> None:
    seen: set[tuple[str, int]] = set()
    previous_by_section: dict[str, int] = {}
    for draft in drafts:
        _classify_and_materialize(draft)
        if draft.sequence is None:
            draft.mark_ambiguous("missing_sequence")
            continue
        key = (draft.section_label, draft.sequence)
        if key in seen:
            draft.mark_ambiguous("duplicate_sequence")
        seen.add(key)
        previous = previous_by_section.get(draft.section_label)
        if previous is not None and draft.sequence > previous + 1:
            draft.mark_ambiguous("sequence_gap")
        previous_by_section[draft.section_label] = draft.sequence


def _classify_and_materialize(draft: ParsedQuestionDraft) -> None:
    sub_parts = [part for part in draft.body if part.kind == "sub"]
    classify_stem = _join_stem_parts(
        [part.text for part in draft.body if part.text.strip()]
    )
    kind = classify_cut_question(
        section_kind=draft.section_kind,
        choice_count=len(draft.choice_candidates),
        substatement_count=len(sub_parts),
        stem=classify_stem,
        has_list_item=draft.has_list_item,
        has_multiple_choice_parent=draft.has_multiple_choice_parent,
        sub_texts=[part.text for part in sub_parts],
        choice_texts=[item.content for item in draft.choice_candidates],
    )
    if kind is InternalQuestionKind.MCQ:
        draft.question_type = public_question_type(kind)
        draft.choices = [_candidate_to_choice(item) for item in draft.choice_candidates]
        draft.body = _body_with_formatted_subs(draft.body)
        return
    if kind is InternalQuestionKind.TRUE_FALSE:
        draft.question_type = public_question_type(kind)
        draft.choices = []
        draft.statements = _statements_from_subs(sub_parts)
        draft.body = [part for part in draft.body if part.kind != "sub"]
        return
    if kind is InternalQuestionKind.ESSAY:
        draft.question_type = public_question_type(kind)
        draft.choices = []
        draft.body = _body_with_formatted_subs(draft.body)
        return
    draft.mark_ambiguous("unknown_structure")
    if draft.choice_candidates:
        draft.question_type = "mcq"
        draft.choices = [_candidate_to_choice(item) for item in draft.choice_candidates]
        draft.body = _body_with_formatted_subs(draft.body)
        return
    draft.question_type = "essay"
    draft.choices = []
    draft.body = _body_with_formatted_subs(draft.body)


def _body_with_formatted_subs(parts: list[BodyPart]) -> list[BodyPart]:
    rendered: list[BodyPart] = []
    for part in parts:
        if part.kind == "sub":
            rendered.append(
                BodyPart(
                    kind="text",
                    text=_format_substatement(part.label, part.text),
                    source_block_ids=list(part.source_block_ids),
                )
            )
        else:
            rendered.append(part)
    return rendered


_PRINTED_VERDICT = re.compile(
    r"^(?P<body>.+?)\s*[|\-–—]\s*(?P<verdict>đúng|sai|Đ|S)\s*$",
    re.IGNORECASE,
)


def _statements_from_subs(parts: list[BodyPart]) -> list[QuestionStatement]:
    statements: list[QuestionStatement] = []
    for part in parts:
        content, verdict = _split_printed_verdict(part.text.strip())
        if not content:
            content = "…"
        statements.append(
            QuestionStatement(
                id=part.label,
                content=content,
                is_correct=verdict,
                source_block_ids=list(part.source_block_ids),
            )
        )
    return statements


def _split_printed_verdict(content: str) -> tuple[str, bool | None]:
    """Split a trailing printed Đúng/Sai marker. Do not infer a key from the claim."""
    match = _PRINTED_VERDICT.match(content)
    if match is None:
        return content, None
    word = match.group("verdict").casefold()
    body = match.group("body").strip()
    if word in {"đúng", "đ"}:
        return body, True
    if word in {"sai", "s"}:
        return body, False
    return content, None


def _format_substatement(label: str, content: str) -> str:
    body = content.strip()
    if body:
        return f"{label}) {body}"
    return f"{label})"


def _candidate_to_choice(item: MarkerCandidate) -> QuestionChoice:
    return QuestionChoice(
        label=item.label,
        content=item.content.strip() or "[empty]",
        source_block_ids=list(item.source_block_ids),
    )


def _consume_body_line(
    draft: ParsedQuestionDraft,
    line: str,
    block: DocumentBlock,
    assigned: set[UUID],
) -> None:
    if _ITEMIZE_BEGIN.match(line) or _ITEMIZE_END.match(line):
        draft.add_block(block)
        assigned.add(block.block_id)
        return

    item = _parse_item_token(line)
    if item is not None:
        kind, label, content = item
        draft.add_block(block)
        assigned.add(block.block_id)
        if kind == "choice":
            _append_choice(draft, label, content, block)
        elif kind == "bullet":
            draft.body.append(
                BodyPart(
                    kind="text",
                    text=_format_bullet(content),
                    source_block_ids=[block.block_id],
                )
            )
            draft.last_kind = "text"
        else:
            _append_substatement(draft, label, content, block)
        return

    if _match_heading(line) is None:
        mcq_match = _MCQ_CHOICE.match(line)
        if mcq_match and mcq_match.group(1) in _MCQ_LABELS:
            draft.add_block(block)
            assigned.add(block.block_id)
            _append_choice(draft, mcq_match.group(1), mcq_match.group(2), block)
            return

    sub = _parse_substatement_line(line)
    if sub is not None:
        label, content = sub
        draft.add_block(block)
        assigned.add(block.block_id)
        _append_substatement(draft, label, content, block)
        return

    inline = _split_inline_statements(line)
    if inline is not None:
        draft.add_block(block)
        assigned.add(block.block_id)
        statement_match = _INLINE_STATEMENT.search(line)
        prefix = line[: statement_match.start()].strip() if statement_match else ""
        if prefix:
            draft.body.append(
                BodyPart(kind="text", text=prefix, source_block_ids=[block.block_id])
            )
            draft.last_kind = "text"
        for label, content in inline:
            _append_substatement(draft, label, content, block)
        return

    table_statement = _parse_table_statement(line)
    if table_statement is not None:
        label, content = table_statement
        draft.add_block(block)
        assigned.add(block.block_id)
        _append_substatement(draft, label, content, block)
        return

    draft.add_block(block)
    assigned.add(block.block_id)
    if _should_continue_open_marker(draft, block):
        _append_to_open(draft, line, block)
        return
    draft.body.append(
        BodyPart(kind="text", text=line, source_block_ids=[block.block_id])
    )
    draft.last_kind = "text"


_INLINE_STATEMENT = re.compile(
    r"(?:(?<=^)|(?<=\s))(?:\(([a-h])\)|([a-h])\))\s+",
)
_VERDICT_HEADER = re.compile(r"đúng|sai", re.IGNORECASE)


def _split_inline_statements(line: str) -> list[tuple[str, str]] | None:
    """Split one line that contains at least two a) b) claims."""
    matches = list(_INLINE_STATEMENT.finditer(line or ""))
    if len(matches) < 2:
        return None
    parts: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        label = (match.group(1) or match.group(2) or "").lower()
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(line)
        content = line[start:end].strip(" \t.;")
        parts.append((label, content))
    return parts


def _parse_table_statement(line: str) -> tuple[str, str] | None:
    """Read an a) claim from a markdown row, including a Đúng/Sai column."""
    text = (line or "").strip()
    if not text.startswith("|"):
        return None
    cells = [cell.strip() for cell in text.strip("|").split("|")]
    if not cells:
        return None
    parsed = _parse_substatement_line(cells[0])
    if parsed is None:
        return None
    label, content = parsed
    extras = [
        cell for cell in cells[1:] if cell and _VERDICT_HEADER.fullmatch(cell) is None
    ]
    if not content and extras:
        content = extras[0]
    return label, content


def _parse_substatement_line(line: str) -> tuple[str, str] | None:
    paren = _PAREN_SUB.match(line)
    if paren:
        return paren.group(1), paren.group(2)
    letter = _LETTER_SUB.match(line)
    if letter:
        return letter.group(1), letter.group(2)
    return None


def _parse_item_token(
    line: str,
) -> tuple[Literal["choice", "sub", "bullet"], str, str] | None:
    match = _ITEM_BRACKET.match(line)
    if not match:
        return None
    inner = match.group(1).strip()
    content = match.group(2)
    if inner in _ITEM_BULLETS:
        return "bullet", "-", content
    paren = _ITEM_INNER_PAREN.match(inner)
    if paren:
        letter = paren.group(1)
        if letter.islower():
            return "sub", letter, content
        return "choice", letter.upper(), content
    closed = _ITEM_INNER_CLOSED.match(inner)
    if closed:
        letter = closed.group(1)
        if letter.isupper():
            return "choice", letter, content
        return "sub", letter, content
    dotted = _ITEM_INNER_LETTER.match(inner)
    if dotted:
        letter = dotted.group(1)
        if letter.isupper():
            return "choice", letter, content
        return "sub", letter, content
    return "bullet", "-", content or inner


def _is_orphan_marker(line: str) -> bool:
    if _ITEMIZE_BEGIN.match(line) or _ITEMIZE_END.match(line):
        return True
    if _parse_item_token(line) is not None:
        return True
    if _MCQ_CHOICE.match(line) and _match_heading(line) is None:
        return True
    if _parse_substatement_line(line) is not None:
        return True
    return False


def _should_continue_open_marker(
    draft: ParsedQuestionDraft, block: DocumentBlock
) -> bool:
    subtype = str(block.metadata.get("mathpix_subtype") or "").strip().lower()
    if subtype in _CONTINUATION_SUBTYPES:
        return draft.last_kind in {"sub", "choice", "text"}
    mathpix_type = str(block.metadata.get("mathpix_type") or "").strip().lower()
    if mathpix_type == "list_item" and draft.last_kind == "sub":
        return True
    return draft.last_kind == "choice"


def _append_to_open(
    draft: ParsedQuestionDraft, line: str, block: DocumentBlock
) -> None:
    if draft.last_kind == "choice" and draft.choice_candidates:
        last = draft.choice_candidates[-1]
        last.content = _join_content(last.content, line)
        last.source_block_ids = _merge_ids(last.source_block_ids, block.block_id)
        return
    if draft.last_kind == "sub":
        for part in reversed(draft.body):
            if part.kind == "sub":
                part.text = _join_content(part.text, line)
                part.source_block_ids = _merge_ids(
                    part.source_block_ids, block.block_id
                )
                return
    if draft.body and draft.body[-1].kind == "text":
        last_part = draft.body[-1]
        last_part.text = _join_content(last_part.text, line)
        last_part.source_block_ids = _merge_ids(
            last_part.source_block_ids, block.block_id
        )
        return
    draft.body.append(
        BodyPart(kind="text", text=line, source_block_ids=[block.block_id])
    )
    draft.last_kind = "text"


def _append_choice(
    draft: ParsedQuestionDraft,
    label: str,
    content: str,
    block: DocumentBlock,
) -> None:
    if any(choice.label.upper() == label.upper() for choice in draft.choice_candidates):
        return
    draft.choice_candidates.append(
        MarkerCandidate(
            label=label, content=content.strip(), source_block_ids=[block.block_id]
        )
    )
    draft.last_kind = "choice"


def _append_substatement(
    draft: ParsedQuestionDraft,
    label: str,
    content: str,
    block: DocumentBlock,
) -> None:
    for part in draft.body:
        if part.kind == "sub" and part.label == label:
            return
    draft.body.append(
        BodyPart(
            kind="sub",
            label=label,
            text=content.strip(),
            source_block_ids=[block.block_id],
        )
    )
    draft.last_kind = "sub"


def _flush_pending_visuals(
    draft: ParsedQuestionDraft,
    pending: list[DocumentBlock],
    assigned: set[UUID],
) -> None:
    for block in pending:
        _attach_visual(draft, block)
        assigned.add(block.block_id)
    pending.clear()


def _attach_visual(draft: ParsedQuestionDraft, block: DocumentBlock) -> None:
    draft.add_block(block)
    markdown = _visual_markdown(block)
    if markdown:
        draft.body.append(
            BodyPart(kind="text", text=markdown, source_block_ids=[block.block_id])
        )
        draft.last_kind = "text"


def _expand_itemize_tokens(line: str) -> list[str]:
    if not line:
        return []
    expanded = (
        line.replace(r"\begin{itemize}", "\n\\begin{itemize}\n")
        .replace(r"\end{itemize}", "\n\\end{itemize}\n")
        .replace(r"\item[", "\n\\item[")
    )
    return [part.strip() for part in expanded.split("\n") if part.strip()]


def _block_lines(block: DocumentBlock) -> list[str]:
    text = (block.text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return []
    pieces: list[str] = []
    last = 0
    for match in _INLINE_QUESTION.finditer(text):
        if match.start() == 0:
            continue
        if _is_contextual_question_ref(text, match.start()):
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
        if candidate.confidence is not None and candidate.confidence > 0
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


def _format_bullet(content: str) -> str:
    body = content.strip()
    return f"- {body}" if body else "-"


def _join_stem_parts(parts: list[str]) -> str:
    cleaned = [part.strip() for part in parts if part.strip()]
    if not cleaned:
        return ""
    result = cleaned[0]
    for part in cleaned[1:]:
        last_line = result.rsplit("\n", 1)[-1]
        if _is_gfm_table_row(last_line) and _is_gfm_table_row(part):
            result = f"{result}\n{part}"
        elif is_stem_list_line(part) or is_stem_list_line(last_line):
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


def _normalize_exam_line(line: str) -> str:
    text = (line or "").strip()
    if text.startswith("}"):
        text = text[1:].strip()
    wrapped = _LATEX_SECTION.match(text)
    if wrapped:
        text = wrapped.group("body").strip()
    else:
        opened = _LATEX_SECTION_OPEN.match(text)
        if opened:
            text = opened.group("body").strip()
    text = re.sub(r"\\(?:sub)*section\*?\{([^}]*)\}", r"\1", text)
    return text.strip()


def is_exam_chrome_stem(stem: str) -> bool:
    """True when the text is exam instruction/header/footer, not a question."""
    text = _normalize_exam_line(stem)
    if not text:
        return False
    if _QUESTION_MARKER.match(text):
        return False
    compact = " ".join(text.split())
    if re.fullmatch(r"(?i)hết", compact):
        return True
    span = _shared_header_span(compact)
    if span is not None:
        leftover = f"{compact[: span[0]]} {compact[span[1] :]}".strip()
        leftover = leftover.strip(" .:;-–")
        if len(leftover) < 8:
            return True
    if not _SECTION_INSTRUCTION.search(compact):
        return False
    if len(compact) <= 220:
        return True
    leftover = _SECTION_INSTRUCTION.sub(" ", compact)
    leftover = re.sub(r"[\s.:)\-–−,/]+", "", leftover)
    return leftover == ""


def _strip_trailing_exam_chrome(stem: str) -> str:
    text = stem or ""
    text = re.sub(r"(?is)\n+\s*(?:\\section\*?\{)?hết\b.*$", "", text).strip()
    text = re.sub(
        r"(?is)\n+\s*[-–*]+\s*thí sinh không được sử dụng.*$",
        "",
        text,
    ).strip()
    text = re.sub(
        r"(?is)\n+\s*[-–*]+\s*cán bộ coi thi không giải thích.*$",
        "",
        text,
    ).strip()
    return text


def _section_kind_from_chrome(text: str) -> str | None:
    compact = " ".join((text or "").casefold().split())
    if not compact:
        return None
    if "đúng" in compact and "sai" in compact:
        return "true_false"
    if "mỗi ý" in compact and "đúng" in compact:
        return "true_false"
    if "chỉ chọn một phương án" in compact:
        return "mcq"
    if "tự luận" in compact:
        return "essay"
    if "trả lời từ câu" in compact or "trả lời ngắn" in compact:
        return "short_answer"
    return None


def _heading_with_chrome_kind(heading: HeadingCandidate, text: str) -> HeadingCandidate:
    chrome = _section_kind_from_chrome(text)
    kind = "true_false" if chrome == "true_false" else (heading.kind or chrome)
    if kind == heading.kind:
        return heading
    return HeadingCandidate(
        label=heading.label,
        title=heading.title,
        purpose=heading.purpose,
        kind=kind,
        remainder="",
    )


def _extract_question_refs(text: str) -> set[int]:
    refs: set[int] = set()
    for match in _QUESTION_REFS.finditer(text or ""):
        start = int(match.group(1))
        end = int(match.group(2))
        lo, hi = (start, end) if start <= end else (end, start)
        if 0 < hi - lo <= _MAX_REF_SPAN:
            refs.update(range(lo, hi + 1))
        else:
            refs.update({start, end})
    return refs


def _has_shared_intent(text: str) -> bool:
    return bool(_SHARED_INTENT.search(text or ""))


def _shared_header_span(text: str) -> tuple[int, int] | None:
    if not _has_shared_intent(text or ""):
        return None
    matches = list(_QUESTION_REFS.finditer(text or ""))
    if not matches:
        return None
    if len(_extract_question_refs(text)) < 2:
        return None
    last = matches[-1]
    cue = _SHARED_INTENT.search(text[: last.end()])
    start = cue.start() if cue is not None else matches[0].start()
    return start, last.end()


def _is_contextual_question_ref(text: str, start: int) -> bool:
    prefix = text[:start]
    if _CONTEXTUAL_CAU.search(prefix):
        return True
    if _RANGE_BEFORE_CAU.search(prefix):
        return True
    if _SHARED_PREFIX.search(prefix):
        return True
    return False


def _begin_shared_context(text: str, block: DocumentBlock) -> _PendingShared | None:
    stripped = (text or "").strip()
    if not stripped or _QUESTION_MARKER.match(stripped):
        return None
    span = _shared_header_span(stripped)
    if span is not None:
        refs = _extract_question_refs(stripped)
        pending = _PendingShared(sequences=refs)
        leftover = stripped[span[1] :].strip(" :.-–")
        pending.add_line(leftover, block)
        return pending
    return None


def _split_shared_context(line: str) -> tuple[str, str | None]:
    span = _shared_header_span(line or "")
    if span is None:
        return line, None
    before = line[: span[0]].strip()
    header = line[span[0] :].strip()
    if not header:
        return line, None
    return before, header


def _split_exam_end(line: str) -> tuple[str, bool]:
    match = re.search(r"(?i)\\section\*?\{hết\}", line)
    if match:
        return line[: match.start()].strip(), True
    if re.fullmatch(r"(?i)hết", line.strip()):
        return "", True
    return line, False


def _apply_and_consume_shared(
    draft: ParsedQuestionDraft | None,
    pending: _PendingShared | None,
) -> _PendingShared | None:
    if draft is None or pending is None or draft.sequence is None:
        return pending
    if draft.sequence not in pending.sequences:
        return pending
    if pending.texts:
        draft.body.insert(
            0,
            BodyPart(
                kind="text",
                text="\n\n".join(pending.texts),
                source_block_ids=list(pending.source_block_ids),
            ),
        )
    for block_id in pending.source_block_ids:
        if block_id not in draft.source_block_ids:
            draft.source_block_ids.append(block_id)
    pending.applied.add(draft.sequence)
    if pending.applied >= pending.sequences:
        return None
    return pending
