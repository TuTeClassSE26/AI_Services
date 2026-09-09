"""CLI script for ingesting curated knowledge datasets into PgVector / InMemory repository.

Usage:
  python scripts/ingest_knowledge_base.py --file data/curated_knowledge/math_grade_10_baseline.json --use-in-memory
  python scripts/ingest_knowledge_base.py --file data/curated_knowledge/math_grade_10_baseline.json --dsn postgresql://postgres:postgres@localhost:5434/tuteclass
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.config import get_settings
from app.retrieval.audit_log import IngestionAuditLogger
from app.retrieval.embedding_client import create_embedding_client
from app.retrieval.embedding_repository import InMemoryEmbeddingRepository, PgVectorEmbeddingRepository
from app.retrieval.knowledge_ingest_service import KnowledgeIngestService
from app.retrieval.quality_gate import KnowledgeQualityGate
from app.schemas.essay_grading import KnowledgeDocument


async def run_ingestion(
    file_path: str,
    dsn: str | None = None,
    use_in_memory: bool = False,
    allow_mock: bool = False,
    audit_dir: str | None = None,
) -> None:
    path = Path(file_path)
    if not path.exists():
        print(f"Error: File not found: {file_path}", file=sys.stderr)
        sys.exit(1)

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    doc_data = data.get("document")
    if not doc_data:
        print("Error: JSON missing 'document' top-level key", file=sys.stderr)
        sys.exit(1)

    items_data = data.get("items", [])
    document = KnowledgeDocument(**doc_data)

    settings = get_settings()
    if allow_mock:
        # Override for local execution if mock is requested
        settings = settings.model_copy(update={"allow_mock_embedding": True})

    quality_gate = KnowledgeQualityGate()

    if use_in_memory:
        print(">> Using InMemoryEmbeddingRepository...")
        repo = InMemoryEmbeddingRepository(
            target_model=settings.embedding_model,
            target_version=settings.embedding_version,
            dimension=settings.embedding_dimension,
        )
    else:
        effective_dsn = dsn or settings.postgres_dsn
        print(f">> Connecting to PgVector at: {effective_dsn}...")
        repo = PgVectorEmbeddingRepository(
            connection_url=effective_dsn,
            target_model=settings.embedding_model,
            target_version=settings.embedding_version,
            dimension=settings.embedding_dimension,
        )

    # Real embedding client instantiation
    embedding_client = None
    if not allow_mock:
        embedding_client = create_embedding_client(settings)
        if embedding_client:
            print(f">> Using Real Embedding Client for model: {settings.embedding_model}...")

    # Audit logger initialization
    audit_logger = IngestionAuditLogger(log_dir=audit_dir or "logs/ingest_audit")

    ingest_service = KnowledgeIngestService(
        settings=settings,
        quality_gate=quality_gate,
        embedding_repo=repo,
        embedding_client=embedding_client,
        audit_logger=audit_logger,
    )

    print(f">> Ingesting document '{document.title}' ({document.id}) with {len(items_data)} items...")
    report = await ingest_service.ingest_with_report(document, items_data)

    print("\n" + "=" * 50)
    print("           INGESTION AUDIT REPORT")
    print("=" * 50)
    print(f"Run ID            : {report.run_id}")
    print(f"Document ID       : {report.document_id}")
    print(f"Total Parsed      : {report.total_parsed}")
    print(f"Accepted Chunks   : {len(report.accepted_chunks)}")
    print(f"Rejected Items    : {len(report.rejected_items)}")
    print(f"Duplicate Items   : {len(report.duplicate_items)}")
    print(f"Execution Latency : {report.execution_time_ms:.2f} ms")
    print(f"Embedding Model   : {settings.embedding_model}")
    print(f"Embedding Version : {settings.embedding_version}")
    print(f"Audit Log File    : {audit_logger.log_dir}")

    if report.rejected_items:
        print("\n--- REJECTED ITEMS ---")
        for rej in report.rejected_items:
            print(f"  - [{rej.item_id}] ({rej.chunk_type}): {', '.join(rej.violations)}")

    if report.duplicate_items:
        print("\n--- DUPLICATE ITEMS ---")
        for dup in report.duplicate_items:
            print(f"  - [{dup.item_id}] Reason: {dup.reason} | Hash: {dup.matching_hash[:16]}... | Canonical: {dup.canonical_parent_id}")

    print("=" * 50)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest Knowledge Base documents into PgVector")
    parser.add_argument("--file", required=True, help="Path to curated JSON knowledge file")
    parser.add_argument("--dsn", default=None, help="PostgreSQL connection string (overrides config)")
    parser.add_argument("--use-in-memory", action="store_true", help="Use in-memory repo instead of PostgreSQL")
    parser.add_argument("--allow-mock-embedding", action="store_true", default=False, help="Allow deterministic pseudo-embedding (opt-in for test only)")
    parser.add_argument("--audit-dir", default=None, help="Directory to persist JSONL audit logs")
    args = parser.parse_args()

    # If running with in-memory flag, default to allow mock unless explicit
    allow_mock = args.allow_mock_embedding or args.use_in_memory

    asyncio.run(
        run_ingestion(
            file_path=args.file,
            dsn=args.dsn,
            use_in_memory=args.use_in_memory,
            allow_mock=allow_mock,
            audit_dir=args.audit_dir,
        )
    )


if __name__ == "__main__":
    main()
