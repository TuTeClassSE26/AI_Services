"""Run real Mathpix/GPT quality check without S3 or RabbitMQ.

Azure + Pix2Tex still work when EXAM_IMPORT_OCR_PROVIDER=azure.
Used from the worker container. Does not print secrets.

    python scripts/quality_exam_import_local.py path/to/file.pdf
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
for candidate in (Path("/app"), ROOT):
    if (candidate / "app").is_dir():
        sys.path.insert(0, str(candidate))
        break

from app.core.config import Settings  # noqa: E402
from app.schemas.exam_imports import (  # noqa: E402
    ExamImportRequested,
    ExamImportResult,
    ObjectStorageReference,
    SourceDocumentType,
)
from app.services.exam_import_stages import (  # noqa: E402
    PreviewDocument,
    SourceDocument,
    StoredExamImportArtifacts,
)
from app.workers.composition import (  # noqa: E402
    FakeArtifactStore,
    build_real_exam_import_pipeline,
)

_CONTENT_TYPES = {
    ".pdf": (SourceDocumentType.PDF, "application/pdf"),
    ".docx": (
        SourceDocumentType.DOCX,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    ".pptx": (
        SourceDocumentType.PPTX,
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ),
    ".doc": (SourceDocumentType.DOC, "application/msword"),
    ".wpd": (SourceDocumentType.WPD, "application/vnd.wordperfect"),
    ".odt": (SourceDocumentType.ODT, "application/vnd.oasis.opendocument.text"),
}


def _source_type(path: Path) -> tuple[SourceDocumentType, str]:
    mapped = _CONTENT_TYPES.get(path.suffix.lower())
    if mapped is None:
        raise SystemExit(f"Unsupported file type: {path.suffix}")
    return mapped


class FileSourceLoader:
    def __init__(self, source: SourceDocument) -> None:
        self._source = source

    async def load(self, job: Any) -> SourceDocument:
        del job
        return self._source


class MemoryArtifactStore(FakeArtifactStore):
    last_result: ExamImportResult | None = None

    async def save(self, job, preview: PreviewDocument, result, media_crops=None):
        del preview, media_crops
        self.last_result = result
        return StoredExamImportArtifacts(
            result=ObjectStorageReference(key=f"memory/{job.job_id}/result.json"),
            preview=ObjectStorageReference(key=f"memory/{job.job_id}/preview.pdf"),
        )


def _summarize(result: ExamImportResult) -> dict[str, Any]:
    block_kinds = Counter(b.block_type.value for b in result.blocks)
    formula_sources = Counter()
    formula_decisions = Counter()
    for block in result.blocks:
        decision = (block.metadata or {}).get("formula_decision")
        if decision:
            formula_decisions[str(decision)] += 1
        for candidate in block.candidates:
            if block.block_type.value == "formula" or str(candidate.source) in {
                "omml",
                "pix2tex",
                "mathpix",
            }:
                formula_sources[str(candidate.source)] += 1
    issue_types = Counter(i.issue_type.value for i in result.review_issues)
    garbage_hits = 0
    questions = []
    for q in result.questions:
        stem = q.stem or ""
        if "semmmm" in stem or stem.count("\\scriptstyle") >= 2:
            garbage_hits += 1
        for c in q.choices:
            content = c.content or ""
            if "semmmm" in content or content.count("\\scriptstyle") >= 2:
                garbage_hits += 1
        questions.append(
            {
                "sequence": q.sequence,
                "questionType": q.question_type,
                "image": q.image,
                "answers": list(q.answers or []),
                "answer": q.answer,
                "stem": stem[:500],
                "choices": [
                    f"{c.label}. {(c.content or '')[:200]}" for c in q.choices
                ],
            }
        )
    return {
        "blocks": len(result.blocks),
        "blockKinds": dict(block_kinds),
        "formulaCandidateSources": dict(formula_sources),
        "formulaDecisions": dict(formula_decisions),
        "questions": len(result.questions),
        "questionSequences": [q.sequence for q in result.questions],
        "questionsWithImage": sum(1 for q in result.questions if q.image),
        "garbageLatexHits": garbage_hits,
        "reviewIssues": len(result.review_issues),
        "issueTypes": dict(issue_types),
        "questionPreview": questions,
    }


async def run_file(path: Path) -> dict[str, Any]:
    settings = Settings()
    source_type, content_type = _source_type(path)
    source = SourceDocument(path.read_bytes(), source_type, path.name)
    store = MemoryArtifactStore()
    pipeline = build_real_exam_import_pipeline(
        settings,
        artifact_store=store,
    )
    pipeline._source_loader = FileSourceLoader(source)  # noqa: SLF001
    job = ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key=f"local/{path.name}", content_type=content_type),
        source_type=source_type,
        original_file_name=path.name,
        correlation_id=f"quality-{path.name}",
    )
    outcome = await pipeline.run(job)
    return _summarize(outcome.result)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    for file_path in args.files:
        if not file_path.exists():
            raise SystemExit(f"Missing file: {file_path}")
        print(f"=== {file_path.name} ===")
        summary = asyncio.run(run_file(file_path))
        print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
