"""Contract tests shared conceptually with the .NET Backend."""

from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.schemas.exam_imports import (
    BoundingBox,
    ExamImportRequested,
    IssueSummary,
    ObjectStorageReference,
    ReviewIssue,
    ReviewIssueType,
    RiskSeverity,
    SourceDocumentType,
)


def test_exam_import_command_serializes_as_camel_case_json() -> None:
    job = ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(
            key="imports/job/original.pdf",
            content_type="application/pdf",
        ),
        source_type=SourceDocumentType.PDF,
        original_file_name="exam.pdf",
    )

    payload = job.model_dump(mode="json", by_alias=True)

    assert payload["schemaVersion"] == 1
    assert UUID(payload["messageId"]) == job.message_id
    assert payload["jobType"] == "ai.exam.import"
    assert payload["sourceType"] == "pdf"
    assert payload["source"]["contentType"] == "application/pdf"


def test_unknown_contract_version_is_rejected() -> None:
    job = ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key="imports/job/original.pdf"),
        source_type=SourceDocumentType.PDF,
        original_file_name="exam.pdf",
    )
    payload = job.model_dump(mode="json", by_alias=True)
    payload["schemaVersion"] = 2

    with pytest.raises(ValidationError):
        ExamImportRequested.model_validate(payload)


def test_bounding_box_must_remain_inside_normalized_page() -> None:
    with pytest.raises(ValidationError):
        BoundingBox(x=0.9, y=0.1, width=0.2, height=0.2)


def test_issue_summary_counts_each_severity() -> None:
    issues = [
        ReviewIssue(
            page_number=1,
            issue_type=ReviewIssueType.LOW_CONFIDENCE,
            severity=RiskSeverity.LOW,
        ),
        ReviewIssue(
            page_number=1,
            issue_type=ReviewIssueType.FORMULA_CONFLICT,
            severity=RiskSeverity.CRITICAL,
        ),
        ReviewIssue(
            page_number=2,
            issue_type=ReviewIssueType.IDENTITY_CONFLICT,
            severity=RiskSeverity.CRITICAL,
        ),
    ]

    summary = IssueSummary.from_issues(issues)

    assert summary.low == 1
    assert summary.medium == 0
    assert summary.high == 0
    assert summary.critical == 2
