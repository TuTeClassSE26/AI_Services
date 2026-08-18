"""Unit tests for the RuleBasedRiskEvaluator."""

import json
from pathlib import Path
from uuid import uuid4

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
async def test_evaluate_structure_anomaly_empty_block(evaluator: RuleBasedRiskEvaluator) -> None:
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
async def test_evaluate_low_confidence_candidate(evaluator: RuleBasedRiskEvaluator) -> None:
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
async def test_evaluate_formula_conflict(evaluator: RuleBasedRiskEvaluator) -> None:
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
    conflict_issue = next(i for i in issues if i.issue_type == ReviewIssueType.FORMULA_CONFLICT)
    assert conflict_issue.severity == RiskSeverity.HIGH
    assert len(conflict_issue.candidates) == 2


@pytest.mark.asyncio
async def test_evaluate_invalid_latex(evaluator: RuleBasedRiskEvaluator) -> None:
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text="\\sqrt{x + 1",
        candidates=[
            Candidate(source="pix2tex", value="\\sqrt{x + 1", confidence=0.9),
        ],
    )
    issues = await evaluator.evaluate([block])
    assert any(i.issue_type == ReviewIssueType.INVALID_LATEX for i in issues)
    latex_issue = next(i for i in issues if i.issue_type == ReviewIssueType.INVALID_LATEX)
    assert latex_issue.severity == RiskSeverity.HIGH


@pytest.mark.asyncio
async def test_evaluate_golden_fixture_blocks(evaluator: RuleBasedRiskEvaluator) -> None:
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
