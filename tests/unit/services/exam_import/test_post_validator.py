"""Unit tests for the default post-validator and post-validation rules."""

from uuid import uuid4

import pytest
from app.schemas.exam_imports import (
    BlockType,
    BoundingBox,
    DocumentBlock,
    QuestionChoice,
    QuestionStatement,
    ReviewIssueType,
    RiskSeverity,
    StructuredQuestion,
)
from app.services.exam_import.post_validation_rules import (
    ForbiddenAnswerRule,
    FormulaPlaceholderRule,
    MissingChoiceRule,
    MissingFigureRule,
    PostValidationLatexRule,
    QuestionMarkerCountRule,
    QuestionSequenceRule,
    TruncatedStatementRule,
)
from app.services.exam_import.post_validator import DefaultPostValidator


@pytest.fixture
def sample_blocks() -> list[DocumentBlock]:
    b1_id = uuid4()
    b2_id = uuid4()
    return [
        DocumentBlock(
            block_id=b1_id,
            page_number=1,
            block_type=BlockType.TEXT,
            bbox=BoundingBox(x=0.1, y=0.1, width=0.8, height=0.1),
            text="Câu 1: Cho đồ thị hàm số như hình vẽ bên.",
        ),
        DocumentBlock(
            block_id=b2_id,
            page_number=1,
            block_type=BlockType.IMAGE,
            bbox=BoundingBox(x=0.1, y=0.25, width=0.8, height=0.3),
            text="[Hình ảnh đồ thị]",
        ),
    ]


@pytest.mark.asyncio
async def test_question_sequence_rule_detects_duplicate_and_missing(
    sample_blocks: list[DocumentBlock],
) -> None:
    rule = QuestionSequenceRule()

    # Questions with gap (1, 3) and duplicate (3, 3)
    q1 = StructuredQuestion(
        sequence=1,
        stem="Câu 1",
        source_block_ids=[sample_blocks[0].block_id],
    )
    q3_a = StructuredQuestion(
        sequence=3,
        stem="Câu 3 A",
        source_block_ids=[sample_blocks[0].block_id],
    )
    q3_b = StructuredQuestion(
        sequence=3,
        stem="Câu 3 B",
        source_block_ids=[sample_blocks[0].block_id],
    )

    issues = rule.validate(sample_blocks, [q1, q3_a, q3_b])

    # Should detect duplicate sequence for 3 and missing sequence for 2
    issue_types = [i.issue_type for i in issues]
    assert ReviewIssueType.QUESTION_SEQUENCE_WARNING in issue_types

    reasons = [i.metadata.get("reason") for i in issues]
    assert "duplicate_sequence" in reasons
    assert "gap_in_sequence" in reasons

    missing_seq_issue = next(
        i for i in issues if i.metadata.get("reason") == "gap_in_sequence"
    )
    assert missing_seq_issue.metadata.get("missing_sequence") == 2
    # Verify BBox and block_id are localized
    assert missing_seq_issue.block_id == sample_blocks[0].block_id
    assert missing_seq_issue.bbox == sample_blocks[0].bbox


@pytest.mark.asyncio
async def test_question_sequence_rule_allows_same_number_in_different_sections(
    sample_blocks: list[DocumentBlock],
) -> None:
    rule = QuestionSequenceRule()
    q1 = StructuredQuestion(
        sequence=1,
        stem="PHẦN I Câu 1",
        source_block_ids=[sample_blocks[0].block_id],
        metadata={"section": {"label": "PHẦN I"}},
    )
    q2 = StructuredQuestion(
        sequence=1,
        stem="PHẦN II Câu 1",
        source_block_ids=[sample_blocks[0].block_id],
        metadata={"section": {"label": "PHẦN II"}},
    )
    q3 = StructuredQuestion(
        sequence=1,
        stem="PHẦN III Câu 1",
        source_block_ids=[sample_blocks[0].block_id],
        metadata={"section": {"label": "PHẦN III"}},
    )
    issues = rule.validate(sample_blocks, [q1, q2, q3])
    assert issues == []


@pytest.mark.asyncio
async def test_question_sequence_rule_flags_duplicate_in_same_section(
    sample_blocks: list[DocumentBlock],
) -> None:
    rule = QuestionSequenceRule()
    q1 = StructuredQuestion(
        sequence=1,
        stem="PHẦN I Câu 1 A",
        source_block_ids=[sample_blocks[0].block_id],
        metadata={"section": {"label": "PHẦN I"}},
    )
    q2 = StructuredQuestion(
        sequence=1,
        stem="PHẦN I Câu 1 B",
        source_block_ids=[sample_blocks[0].block_id],
        metadata={"section": {"label": "PHẦN I"}},
    )
    issues = rule.validate(sample_blocks, [q1, q2])
    assert any(i.metadata.get("reason") == "duplicate_sequence" for i in issues)


@pytest.mark.asyncio
async def test_missing_choice_rule_detects_incomplete_options_and_empty_content(
    sample_blocks: list[DocumentBlock],
) -> None:
    rule = MissingChoiceRule()

    # Question with incomplete choices (only A, B) and choice with empty content
    q1 = StructuredQuestion(
        sequence=1,
        stem="Câu 1",
        choices=[
            QuestionChoice(
                label="A", content="2", source_block_ids=[sample_blocks[0].block_id]
            ),
            QuestionChoice(
                label="B", content="   ", source_block_ids=[sample_blocks[0].block_id]
            ),
        ],
        source_block_ids=[sample_blocks[0].block_id],
    )

    issues = rule.validate(sample_blocks, [q1])

    assert any("empty content" in i.message for i in issues)
    assert not any("missing" in i.message.lower() for i in issues)


@pytest.mark.asyncio
async def test_missing_choice_rule_handles_true_false_questions(
    sample_blocks: list[DocumentBlock],
) -> None:
    rule = MissingChoiceRule()

    q_tf = StructuredQuestion(
        sequence=1,
        stem="Câu 1: Chọn Đúng hoặc Sai",
        choices=[
            QuestionChoice(
                label="Đ", content="Đúng", source_block_ids=[sample_blocks[0].block_id]
            ),
            QuestionChoice(
                label="S", content="Sai", source_block_ids=[sample_blocks[0].block_id]
            ),
        ],
        source_block_ids=[sample_blocks[0].block_id],
    )

    issues = rule.validate(sample_blocks, [q_tf])
    # True / False should not require C, D choices
    assert len(issues) == 0


def test_truncated_statement_rule_flags_cut_off_claims(
    sample_blocks: list[DocumentBlock],
) -> None:
    rule = TruncatedStatementRule()
    question = StructuredQuestion(
        sequence=1,
        stem="Câu 1. Điện phân đồng xu.",
        question_type="true_false",
        statements=[
            QuestionStatement(id="a", content="Cân đồng xu trước khi điện phân."),
            QuestionStatement(id="b", content="-Nối đồng xu với"),
        ],
        source_block_ids=[sample_blocks[0].block_id],
    )
    issues = rule.validate(sample_blocks, [question])
    assert any(
        issue.metadata.get("reason") == "truncated_statement" for issue in issues
    )


@pytest.mark.asyncio
async def test_missing_figure_rule_detects_unlinked_visual_reference() -> None:
    rule = MissingFigureRule()

    b1_id = uuid4()
    bbox = BoundingBox(x=0.1, y=0.1, width=0.8, height=0.2)
    blocks = [
        DocumentBlock(
            block_id=b1_id,
            page_number=1,
            block_type=BlockType.TEXT,
            bbox=bbox,
            text="Câu 1: Cho hàm số có đồ thị như hình vẽ bên.",
        )
    ]

    q1 = StructuredQuestion(
        sequence=1,
        stem="Cho hàm số có đồ thị như hình vẽ bên. Giá trị cực đại bằng:",
        choices=[
            QuestionChoice(label="A", content="1"),
            QuestionChoice(label="B", content="2"),
            QuestionChoice(label="C", content="3"),
            QuestionChoice(label="D", content="4"),
        ],
        source_block_ids=[b1_id],  # Only references text block
    )

    issues = rule.validate(blocks, [q1])

    assert len(issues) == 1
    assert issues[0].issue_type == ReviewIssueType.MISSING_FIGURE
    assert issues[0].severity == RiskSeverity.HIGH
    assert issues[0].bbox == bbox


def test_missing_figure_rule_ignores_do_thi_ham_so_without_a_figure_pointer() -> None:
    rule = MissingFigureRule()
    block_id = uuid4()
    blocks = [
        DocumentBlock(
            block_id=block_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Khảo sát đồ thị hàm số",
        )
    ]
    question = StructuredQuestion(
        sequence=1,
        stem="Khảo sát và vẽ đồ thị hàm số $y = x^3 - 3x$.",
        choices=[
            QuestionChoice(label="A", content="1"),
            QuestionChoice(label="B", content="2"),
        ],
        source_block_ids=[block_id],
    )

    assert rule.validate(blocks, [question]) == []


@pytest.mark.asyncio
async def test_missing_figure_rule_passes_when_image_is_linked() -> None:
    rule = MissingFigureRule()

    text_id = uuid4()
    image_id = uuid4()
    blocks = [
        DocumentBlock(
            block_id=text_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1: Cho hàm số có đồ thị như hình vẽ bên.",
        ),
        DocumentBlock(
            block_id=image_id,
            page_number=1,
            block_type=BlockType.IMAGE,
            text="[Hình ảnh đồ thị]",
        ),
    ]

    q1 = StructuredQuestion(
        sequence=1,
        stem="Cho hàm số có đồ thị như hình vẽ bên. Giá trị cực đại bằng:",
        choices=[
            QuestionChoice(label="A", content="1"),
            QuestionChoice(label="B", content="2"),
            QuestionChoice(label="C", content="3"),
            QuestionChoice(label="D", content="4"),
        ],
        source_block_ids=[text_id, image_id],  # Links image block
    )

    issues = rule.validate(blocks, [q1])
    assert len(issues) == 0


@pytest.mark.asyncio
async def test_post_validation_latex_rule_detects_unbalanced_math_and_environments() -> (
    None
):
    rule = PostValidationLatexRule()

    b1_id = uuid4()
    blocks = [
        DocumentBlock(
            block_id=b1_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Test",
        )
    ]

    # Stem with unclosed \begin{cases} and Choice with unbalanced dollar signs
    q1 = StructuredQuestion(
        sequence=1,
        stem="Hệ phương trình \\begin{cases} x + y = 1 \\\\ x - y = 2",  # Missing \end{cases}
        choices=[
            QuestionChoice(label="A", content="$x + 1"),  # Odd dollar count
            QuestionChoice(label="B", content="\\frac{1}{2}"),
            QuestionChoice(label="C", content="3"),
            QuestionChoice(label="D", content="4"),
        ],
        source_block_ids=[b1_id],
    )

    issues = rule.validate(blocks, [q1])

    assert len(issues) == 2
    assert all(i.issue_type == ReviewIssueType.INVALID_LATEX for i in issues)


def test_post_validation_latex_ignores_title_shards_outside_questions() -> None:
    rule = PostValidationLatexRule()
    title_id = uuid4()
    question_id = uuid4()
    blocks = [
        DocumentBlock(
            block_id=title_id,
            page_number=1,
            block_type=BlockType.FORMULA,
            text=r"\title{ THỬ SÚC TRƯỚC KÌ THI 2019",
        ),
        DocumentBlock(
            block_id=question_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Cho hàm số y = f(x).",
        ),
    ]
    question = StructuredQuestion(
        sequence=1,
        stem="Cho hàm số y = f(x).",
        choices=[
            QuestionChoice(label="A", content="0"),
            QuestionChoice(label="B", content="1"),
            QuestionChoice(label="C", content="2"),
            QuestionChoice(label="D", content="4"),
        ],
        source_block_ids=[question_id],
    )

    assert rule.validate(blocks, [question]) == []


@pytest.mark.asyncio
async def test_formula_placeholder_rule_flags_stem_and_choice() -> None:
    rule = FormulaPlaceholderRule()
    block_id = uuid4()
    blocks = [
        DocumentBlock(
            block_id=block_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1",
        )
    ]
    question = StructuredQuestion(
        sequence=1,
        stem="Tính :formula:",
        choices=[
            QuestionChoice(label="A", content="[formula]"),
            QuestionChoice(label="B", content="2"),
        ],
        source_block_ids=[block_id],
    )
    issues = rule.validate(blocks, [question])
    assert len(issues) == 2
    assert all(i.issue_type == ReviewIssueType.STRUCTURE_ANOMALY for i in issues)
    assert all(i.metadata.get("reason") == "formula_placeholder" for i in issues)


@pytest.mark.asyncio
async def test_question_marker_count_rule_detects_over_split() -> None:
    rule = QuestionMarkerCountRule()
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. A  Câu 2. B  Câu 3. C",
        )
    ]
    questions = [
        StructuredQuestion(
            sequence=i, stem=f"Câu {i}", source_block_ids=[blocks[0].block_id]
        )
        for i in range(1, 10)
    ]
    issues = rule.validate(blocks, questions)
    assert len(issues) == 1
    assert issues[0].issue_type == ReviewIssueType.QUESTION_SEQUENCE_WARNING
    assert issues[0].metadata["expected_from_markers"] == 3
    assert issues[0].metadata["actual"] == 9
    assert issues[0].metadata["reason"] == "marker_count_mismatch"


@pytest.mark.asyncio
async def test_question_marker_count_rule_counts_repeated_cau_numbers() -> None:
    rule = QuestionMarkerCountRule()
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. A  Câu 2. B",
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="Câu 1. C  Câu 2. D",
        ),
    ]
    questions = [
        StructuredQuestion(
            sequence=1, stem="I.1", source_block_ids=[blocks[0].block_id]
        ),
        StructuredQuestion(
            sequence=2, stem="I.2", source_block_ids=[blocks[0].block_id]
        ),
        StructuredQuestion(
            sequence=1, stem="II.1", source_block_ids=[blocks[1].block_id]
        ),
        StructuredQuestion(
            sequence=2, stem="II.2", source_block_ids=[blocks[1].block_id]
        ),
    ]
    assert rule.validate(blocks, questions) == []


@pytest.mark.asyncio
async def test_question_marker_count_rule_passes_when_close() -> None:
    rule = QuestionMarkerCountRule()
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. A  Câu 2. B",
        )
    ]
    questions = [
        StructuredQuestion(
            sequence=1, stem="Câu 1", source_block_ids=[blocks[0].block_id]
        ),
        StructuredQuestion(
            sequence=2, stem="Câu 2", source_block_ids=[blocks[0].block_id]
        ),
    ]
    assert rule.validate(blocks, questions) == []


@pytest.mark.asyncio
async def test_default_post_validator_e2e(sample_blocks: list[DocumentBlock]) -> None:
    validator = DefaultPostValidator()

    # Valid question with proper LaTeX matrix environment
    valid_q = StructuredQuestion(
        sequence=1,
        stem="Cho đồ thị hàm số như hình vẽ bên. Ma trận $A = \\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}$.",
        choices=[
            QuestionChoice(
                label="A", content="1", source_block_ids=[sample_blocks[0].block_id]
            ),
            QuestionChoice(
                label="B", content="2", source_block_ids=[sample_blocks[0].block_id]
            ),
            QuestionChoice(
                label="C", content="3", source_block_ids=[sample_blocks[0].block_id]
            ),
            QuestionChoice(
                label="D", content="4", source_block_ids=[sample_blocks[0].block_id]
            ),
        ],
        source_block_ids=[sample_blocks[0].block_id, sample_blocks[1].block_id],
    )

    issues = await validator.validate(sample_blocks, [valid_q])
    assert issues == []


def test_forbidden_answer_rule_flags_solved_keys() -> None:
    question = StructuredQuestion(
        sequence=1,
        stem="Câu 1",
        answer="A",
        source_block_ids=[],
    )
    issues = ForbiddenAnswerRule().validate([], [question])
    assert len(issues) == 1
    assert issues[0].metadata["reason"] == "forbidden_answer_extraction"
