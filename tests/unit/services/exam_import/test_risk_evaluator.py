"""Unit tests for the RuleBasedRiskEvaluator."""

import json
from pathlib import Path

import pytest
from app.schemas.exam_imports import (
    BlockType,
    Candidate,
    DocumentBlock,
    ReviewIssueType,
    RiskSeverity,
)
from app.services.exam_import.rule_based_risk_evaluator import RuleBasedRiskEvaluator


@pytest.fixture
def evaluator() -> RuleBasedRiskEvaluator:
    return RuleBasedRiskEvaluator(confidence_threshold=0.75)


@pytest.mark.asyncio
async def test_evaluate_empty_blocks_safe(evaluator: RuleBasedRiskEvaluator) -> None:
    issues = await evaluator.evaluate([])
    assert issues == []


@pytest.mark.asyncio
async def test_evaluate_structure_anomaly_empty_block(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="",
        candidates=[],
    )
    issues = await evaluator.evaluate([block])
    assert len(issues) == 1
    assert issues[0].issue_type == ReviewIssueType.STRUCTURE_ANOMALY
    assert issues[0].severity == RiskSeverity.LOW


@pytest.mark.asyncio
async def test_evaluate_structure_anomaly_whitespace_only(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="   \t\n   ",
        candidates=[],
    )
    issues = await evaluator.evaluate([block])
    assert len(issues) == 1
    assert issues[0].issue_type == ReviewIssueType.STRUCTURE_ANOMALY


@pytest.mark.asyncio
async def test_evaluate_image_and_table_blocks_with_bbox_not_anomalous(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    from app.schemas.exam_imports import BoundingBox

    image_block = DocumentBlock(
        page_number=1,
        block_type=BlockType.IMAGE,
        bbox=BoundingBox(x=0.1, y=0.1, width=0.5, height=0.5),
    )
    table_block = DocumentBlock(
        page_number=1,
        block_type=BlockType.TABLE,
        bbox=BoundingBox(x=0.0, y=0.1, width=0.8, height=0.4),
    )
    issues = await evaluator.evaluate([image_block, table_block])
    assert issues == []


@pytest.mark.asyncio
async def test_evaluate_low_confidence_candidate(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="Sample text",
        candidates=[
            Candidate(source="azure", value="Sample text", confidence=0.5),
        ],
    )
    issues = await evaluator.evaluate([block])
    assert len(issues) == 1
    assert issues[0].issue_type == ReviewIssueType.LOW_CONFIDENCE
    assert issues[0].severity == RiskSeverity.MEDIUM
    assert issues[0].block_id == block.block_id


@pytest.mark.asyncio
async def test_evaluate_skips_conflict_when_formula_locked(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text="x^2",
        candidates=[
            Candidate(source="azure", value="x^2", confidence=0.9),
            Candidate(source="pix2tex", value="x^{2}+1", confidence=None),
        ],
        metadata={
            "formula_decision": "lock",
            "chosen_latex": "x^2",
            "chosen_source": "azure",
        },
    )
    issues = await evaluator.evaluate([block])
    assert not any(i.issue_type == ReviewIssueType.FORMULA_CONFLICT for i in issues)


@pytest.mark.asyncio
async def test_evaluate_skips_conflict_when_not_formula(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text="y",
        candidates=[
            Candidate(source="azure", value="y", confidence=0.9),
            Candidate(source="pix2tex", value=r"\mathbf{y}", confidence=None),
        ],
        metadata={"formula_decision": "not_formula", "chosen_latex": "y"},
    )
    issues = await evaluator.evaluate([block])
    assert not any(i.issue_type == ReviewIssueType.FORMULA_CONFLICT for i in issues)


@pytest.mark.asyncio
async def test_evaluate_formula_formatting_not_conflict(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text="x^2",
        candidates=[
            Candidate(source="azure", value="x^2", confidence=0.9),
            Candidate(source="pix2tex", value="x^{2}", confidence=None),
        ],
    )
    issues = await evaluator.evaluate([block])
    assert not any(i.issue_type == ReviewIssueType.FORMULA_CONFLICT for i in issues)


@pytest.mark.asyncio
async def test_evaluate_placeholder_vs_real_latex_not_conflict(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text="[formula]",
        candidates=[
            Candidate(source="azure", value="[formula]", confidence=0.2),
            Candidate(source="pix2tex", value=r"\frac{a}{b}", confidence=None),
        ],
    )
    issues = await evaluator.evaluate([block])
    assert not any(i.issue_type == ReviewIssueType.FORMULA_CONFLICT for i in issues)


@pytest.mark.asyncio
async def test_evaluate_real_latex_conflict_still_fires(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text="x^2",
        candidates=[
            Candidate(source="azure", value="x^2", confidence=0.9),
            Candidate(source="pix2tex", value="x^{2}+1", confidence=None),
        ],
    )
    issues = await evaluator.evaluate([block])
    assert any(i.issue_type == ReviewIssueType.FORMULA_CONFLICT for i in issues)


@pytest.mark.asyncio
async def test_evaluate_formula_conflict_multi_source(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text="\\frac{a}{b}",
        candidates=[
            Candidate(source="azure", value="\\frac{a}{b}", confidence=0.9),
            Candidate(source="pix2tex", value="\\frac{a}{6}", confidence=0.9),
        ],
    )
    issues = await evaluator.evaluate([block])
    assert any(i.issue_type == ReviewIssueType.FORMULA_CONFLICT for i in issues)
    conflict_issue = next(
        i for i in issues if i.issue_type == ReviewIssueType.FORMULA_CONFLICT
    )
    assert conflict_issue.severity == RiskSeverity.HIGH
    assert len(conflict_issue.candidates) == 2
    assert "multiple sources" in conflict_issue.message


@pytest.mark.asyncio
async def test_evaluate_conflict_single_source(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="x + 1",
        candidates=[
            Candidate(source="azure", value="x + 1", confidence=0.9),
            Candidate(source="azure", value="x + 2", confidence=0.9),
        ],
    )
    issues = await evaluator.evaluate([block])
    assert any(i.issue_type == ReviewIssueType.IDENTITY_CONFLICT for i in issues)
    conflict_issue = next(
        i for i in issues if i.issue_type == ReviewIssueType.IDENTITY_CONFLICT
    )
    assert (
        "single source" in conflict_issue.message or "azure" in conflict_issue.message
    )


@pytest.mark.asyncio
async def test_evaluate_invalid_latex_deterministic_order(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    # Multiple invalid candidates: should deterministically flag the first one encountered
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text="\\frac{a",
        candidates=[
            Candidate(source="azure", value="\\frac{a", confidence=0.9),
            Candidate(source="pix2tex", value="\\sqrt{b", confidence=0.9),
        ],
    )
    issues = await evaluator.evaluate([block])
    assert any(i.issue_type == ReviewIssueType.INVALID_LATEX for i in issues)
    latex_issue = next(
        i for i in issues if i.issue_type == ReviewIssueType.INVALID_LATEX
    )
    assert "\\frac{a" in latex_issue.message


def _issue_golden_key(payload: dict) -> tuple:
    return (
        payload.get("blockId"),
        payload.get("issueType"),
        payload.get("message"),
    )


@pytest.mark.asyncio
async def test_evaluate_golden_fixture_blocks(
    evaluator: RuleBasedRiskEvaluator,
) -> None:
    fixture_path = Path("tests/fixtures/exam_import/expected/document_blocks.json")
    assert fixture_path.exists(), "document_blocks.json fixture must exist"

    with open(fixture_path, encoding="utf-8") as f:
        data = json.load(f)

    blocks = [DocumentBlock.model_validate(item) for item in data]
    issues = await evaluator.evaluate(blocks)

    # We expect issues for low conf, formula conflict, invalid latex, and empty block
    issue_types = {i.issue_type for i in issues}
    assert ReviewIssueType.LOW_CONFIDENCE in issue_types
    assert ReviewIssueType.FORMULA_CONFLICT in issue_types
    assert ReviewIssueType.INVALID_LATEX in issue_types
    assert ReviewIssueType.STRUCTURE_ANOMALY in issue_types

    golden_path = Path("tests/fixtures/exam_import/expected/review_issues.json")
    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    actual = [
        issue.model_dump(mode="json", by_alias=True, exclude={"issue_id"})
        for issue in issues
    ]
    assert sorted(actual, key=_issue_golden_key) == sorted(
        golden, key=_issue_golden_key
    )
    assert any(item["issueType"] == "formulaConflict" for item in golden)


@pytest.mark.asyncio
async def test_evaluate_with_custom_rule_plugin() -> None:
    """Test that custom RiskRule plugins can be plugged into RuleBasedRiskEvaluator seamlessly."""
    from app.schemas.exam_imports import ReviewIssue

    class CustomWatermarkRule:
        def evaluate_block(self, block: DocumentBlock) -> list[ReviewIssue]:
            if block.text and "WATERMARK" in block.text:
                return [
                    ReviewIssue(
                        page_number=block.page_number,
                        block_id=block.block_id,
                        issue_type=ReviewIssueType.STRUCTURE_ANOMALY,
                        severity=RiskSeverity.HIGH,
                        message="Watermark text detected",
                    )
                ]
            return []

    custom_evaluator = RuleBasedRiskEvaluator(rules=[CustomWatermarkRule()])
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="Sample test with WATERMARK text",
    )
    issues = await custom_evaluator.evaluate([block])
    assert len(issues) == 1
    assert issues[0].message == "Watermark text detected"
    assert issues[0].severity == RiskSeverity.HIGH
