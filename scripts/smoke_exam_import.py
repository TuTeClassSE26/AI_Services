"""Smoke 1 PDF + 1 DOCX through a running real exam-import worker.

Requires Docker Compose worker (`EXAM_IMPORT_PIPELINE_MODE=real`), filled `.env`
keys, and the source fixtures. Does not print secrets.

    docker compose up --build
    python scripts/smoke_exam_import.py

Optional pytest (not in default CI):

    pytest -m requires_providers
    EXAM_IMPORT_RUN_PROVIDER_SMOKE=1 pytest -m requires_providers
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.clients.s3_client import S3Client  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.messaging.publisher import MessagePublisher  # noqa: E402
from app.messaging.rabbitmq import RabbitMQConnection  # noqa: E402
from app.messaging.topology import declare_topology  # noqa: E402
from app.schemas.exam_imports import (  # noqa: E402
    EXAM_IMPORT_COMPLETED_ROUTING_KEY,
    EXAM_IMPORT_FAILED_ROUTING_KEY,
    EXAM_IMPORT_REQUESTED_ROUTING_KEY,
    ExamImportCompleted,
    ExamImportFailed,
    ExamImportRequested,
    ExamImportResult,
    ObjectStorageReference,
    SourceDocumentType,
)
from app.services.exam_import.artifact_keys import build_result_key  # noqa: E402

FIXTURE_DIR = ROOT / "tests" / "fixtures" / "exam_import"
_DOCX_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


def _require_provider_settings(settings: Settings) -> None:
    missing: list[str] = []
    if not settings.openai_api_key:
        missing.append("OPENAI_API_KEY")
    provider = settings.exam_import_ocr_provider
    if provider == "azure":
        if not settings.azure_document_intelligence_endpoint:
            missing.append("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
        if not settings.azure_document_intelligence_api_key:
            missing.append("AZURE_DOCUMENT_INTELLIGENCE_API_KEY")
    else:
        if not settings.mathpix_app_id:
            missing.append("MATHPIX_APP_ID")
        if not settings.mathpix_app_key:
            missing.append("MATHPIX_APP_KEY")
    if not settings.aws_access_key_id:
        missing.append("AWS_ACCESS_KEY_ID")
    if not settings.aws_secret_access_key:
        missing.append("AWS_SECRET_ACCESS_KEY")
    if not settings.aws_region:
        missing.append("AWS_REGION")
    if not settings.aws_s3_bucket:
        missing.append("AWS_S3_BUCKET")
    if missing:
        raise SystemExit(
            "Missing provider configuration: " + ", ".join(missing)
        )


async def _wait_job_event(queue, job_id, timeout: float) -> bytes:
    deadline = asyncio.get_event_loop().time() + timeout
    while True:
        remaining = deadline - asyncio.get_event_loop().time()
        if remaining <= 0:
            raise TimeoutError(f"timed out waiting for job {job_id}")
        message = await asyncio.wait_for(queue.get(timeout=remaining), timeout=remaining)
        async with message.process():
            if message.routing_key not in {
                EXAM_IMPORT_COMPLETED_ROUTING_KEY,
                EXAM_IMPORT_FAILED_ROUTING_KEY,
            }:
                continue
            payload = json.loads(message.body)
            if str(payload.get("jobId")) != str(job_id):
                continue
            if message.routing_key == EXAM_IMPORT_FAILED_ROUTING_KEY:
                failed = ExamImportFailed.model_validate_json(message.body)
                raise RuntimeError(
                    f"job failed error_code={failed.error_code} "
                    f"message={failed.error_message}"
                )
            return bytes(message.body)


async def smoke_one_file(
    *,
    settings: Settings,
    s3_client: S3Client,
    publisher: MessagePublisher,
    events,
    file_path: Path,
    source_type: SourceDocumentType,
    content_type: str,
    timeout_seconds: float,
) -> ExamImportResult:
    job_id = uuid4()
    document_id = uuid4()
    source_key = f"imports/smoke/{job_id}/original{file_path.suffix}"
    await s3_client.put_bytes(source_key, file_path.read_bytes(), content_type)
    command = ExamImportRequested(
        job_id=job_id,
        document_id=document_id,
        tenant_id=uuid4(),
        source=ObjectStorageReference(key=source_key, content_type=content_type),
        source_type=source_type,
        original_file_name=file_path.name,
        correlation_id=f"smoke-{job_id}",
    )
    await publisher.publish(EXAM_IMPORT_REQUESTED_ROUTING_KEY, command)
    body = await _wait_job_event(events, job_id, timeout_seconds)
    completed = ExamImportCompleted.model_validate_json(body)
    assert completed.preview.key
    result_key = completed.result.key or build_result_key(
        job_id, settings.exam_import_artifact_prefix
    )
    raw = await s3_client.get_object(result_key)
    result = ExamImportResult.model_validate_json(raw)
    if result.document_id != document_id:
        raise RuntimeError("result.json document_id does not match the command")
    if not isinstance(result.review_issues, list):
        raise RuntimeError("result.json review_issues is not a list")
    return result


async def run_smoke(timeout_seconds: float = 180.0) -> None:
    settings = Settings()
    _require_provider_settings(settings)
    pdf_path = FIXTURE_DIR / "sample_text.pdf"
    docx_path = FIXTURE_DIR / "sample_omml.docx"
    if not pdf_path.exists() or not docx_path.exists():
        raise SystemExit(
            "Missing fixtures. Run: python tests/fixtures/exam_import/generate_fixtures.py"
        )

    connection = RabbitMQConnection(settings)
    s3_client = S3Client(settings)
    await connection.connect()
    try:
        topology = await declare_topology(connection.channel, settings)
        events = await connection.channel.declare_queue(
            exclusive=True, auto_delete=True
        )
        await events.bind(topology.event_exchange, routing_key="#")
        publisher = MessagePublisher(connection, settings.rabbitmq_command_exchange)

        pdf_result = await smoke_one_file(
            settings=settings,
            s3_client=s3_client,
            publisher=publisher,
            events=events,
            file_path=pdf_path,
            source_type=SourceDocumentType.PDF,
            content_type="application/pdf",
            timeout_seconds=timeout_seconds,
        )
        print(
            f"PDF smoke ok questions={len(pdf_result.questions)} "
            f"issues={len(pdf_result.review_issues)} blocks={len(pdf_result.blocks)}"
        )

        docx_result = await smoke_one_file(
            settings=settings,
            s3_client=s3_client,
            publisher=publisher,
            events=events,
            file_path=docx_path,
            source_type=SourceDocumentType.DOCX,
            content_type=_DOCX_TYPE,
            timeout_seconds=timeout_seconds,
        )
        print(
            f"DOCX smoke ok questions={len(docx_result.questions)} "
            f"issues={len(docx_result.review_issues)} blocks={len(docx_result.blocks)}"
        )
    finally:
        await connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=180.0)
    args = parser.parse_args()
    asyncio.run(run_smoke(timeout_seconds=args.timeout))


if __name__ == "__main__":
    main()
