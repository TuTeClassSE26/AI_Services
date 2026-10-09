"""Audit Logger for Knowledge Ingestion Pipeline.

Persists ingestion execution reports, rejected items, and duplicate records
into structured JSONL files for governance, observability, and review.
"""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.services.essay_grading_stages import IngestReport

logger = logging.getLogger(__name__)


class IngestionAuditLogger:
    """Logs and persists ingestion audit records to local JSONL storage or custom destination."""

    def __init__(
        self,
        log_dir: str | Path = "logs/ingest_audit",
        strict: bool = True,
    ) -> None:
        self._log_dir = Path(log_dir)
        self._strict = strict
        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            if self._strict:
                raise OSError(
                    f"Failed to create ingestion audit log directory {self._log_dir}: {exc}"
                ) from exc
            logger.error("Failed to create audit log directory: %s", exc)

    @property
    def log_dir(self) -> Path:
        """Return the directory containing grading audit records."""
        return self._log_dir

    def log_report(self, report: IngestReport) -> Path:
        """Persist an IngestReport and all rejected/duplicate items to a JSONL audit file."""
        log_file = (
            self._log_dir / f"ingest_audit_{datetime.now(UTC).strftime('%Y%m%d')}.jsonl"
        )

        record: dict[str, Any] = {
            "run_id": report.run_id,
            "timestamp": report.timestamp,
            "document_id": report.document_id,
            "total_parsed": report.total_parsed,
            "total_indexed": report.total_indexed,
            "accepted_count": len(report.accepted_chunks),
            "rejected_count": len(report.rejected_items),
            "duplicate_count": len(report.duplicate_items),
            "execution_time_ms": report.execution_time_ms,
            "accepted_chunk_ids": [c.id for c in report.accepted_chunks],
            "rejected_items": [
                {
                    "item_id": r.item_id,
                    "chunk_type": r.chunk_type,
                    "violations": list(r.violations),
                    "raw_content_preview": r.raw_content_preview,
                }
                for r in report.rejected_items
            ],
            "duplicate_items": [
                {
                    "item_id": d.item_id,
                    "reason": d.reason,
                    "matching_hash": d.matching_hash,
                    "canonical_parent_id": d.canonical_parent_id,
                }
                for d in report.duplicate_items
            ],
        }

        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception as exc:
            logger.error("Failed to write ingestion audit record: %s", exc)
            if self._strict:
                raise OSError(
                    f"Failed to write ingestion audit trail to {log_file}: {exc}"
                ) from exc

        return log_file
