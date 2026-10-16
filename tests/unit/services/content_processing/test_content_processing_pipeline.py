"""Unit tests for content processing (mocked Mathpix and in-memory storage)."""

from __future__ import annotations

from io import BytesIO
from uuid import uuid4

import pytest
from app.clients.mathpix_client import (
    MathpixDocumentContentResult,
    MathpixFigure,
    MathpixImageLine,
    MathpixImageResult,
)
from app.core.config import Settings
from app.core.exceptions import RetryableJobError
from app.schemas.content_processing import (
    AttachmentKind,
    AttachmentProcessingStatus,
    ContentProcessRequested,
    ProcessedFigure,
    ProcessedFileAttachment,
    SourceAnswer,
    SourceAttachment,
)
from app.schemas.exam_imports import ObjectStorageReference
from app.schemas.teacher_reference import ExtractTeacherReferenceRequest
from app.services.content_processing.image_processor import compose_mmd_with_figures
from app.services.content_processing.memory_store import InMemoryObjectStorage
from app.workers.composition import build_content_processing_pipeline
from PIL import Image


def _png_bytes(width: int = 120, height: int = 90) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), (240, 240, 240)).save(buffer, format="PNG")
    return buffer.getvalue()


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        content_processing_artifact_prefix="content",
        content_processing_max_concurrency=2,
        content_processing_crop_padding_px=2,
        aws_s3_bucket="tuteclass-test",
    )


class ScriptedOcr:
    def __init__(self) -> None:
        self.image_calls = 0
        self.document_calls = 0
        self.image_results: list[MathpixImageResult | Exception] = []
        self.document_results: list[MathpixDocumentContentResult | Exception] = []

    async def process_image(
        self,
        content: bytes,
        content_type: str | None = None,
    ) -> MathpixImageResult:
        del content, content_type
        self.image_calls += 1
        result = self.image_results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    async def process_document_content(
        self,
        content: bytes,
        file_name: str,
    ) -> MathpixDocumentContentResult:
        del content, file_name
        self.document_calls += 1
        result = self.document_results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def _job(
    *,
    text: str = "",
    attachments: list[SourceAttachment] | None = None,
    teacher: SourceAnswer | None = None,
) -> ContentProcessRequested:
    return ContentProcessRequested(
        assignment_id=uuid4(),
        question_id=uuid4(),
        attempt_id=uuid4(),
        student_answer=SourceAnswer(text=text, attachments=attachments or []),
        teacher_reference=teacher,
    )


def _image_attachment(key: str, order_index: int = 0) -> SourceAttachment:
    return SourceAttachment(
        attachment_id=uuid4(),
        order_index=order_index,
        kind=AttachmentKind.IMAGE,
        source=ObjectStorageReference(key=key),
        file_name="page.png",
        content_type="image/png",
    )


def _pdf_attachment(key: str, order_index: int = 0) -> SourceAttachment:
    return SourceAttachment(
        attachment_id=uuid4(),
        order_index=order_index,
        kind=AttachmentKind.PDF,
        source=ObjectStorageReference(key=key),
        file_name="work.pdf",
        content_type="application/pdf",
    )


def _pipeline(storage: InMemoryObjectStorage, ocr: ScriptedOcr):
    return build_content_processing_pipeline(_settings(), storage=storage, ocr=ocr)


@pytest.mark.asyncio
async def test_text_only_does_not_call_mathpix() -> None:
    ocr = ScriptedOcr()
    storage = InMemoryObjectStorage()
    job = _job(text="Ta có AB = AC nên tam giác cân.")

    outcome = await _pipeline(storage, ocr).run(job)

    assert ocr.image_calls == 0
    assert ocr.document_calls == 0
    assert outcome.processed.student.text == "Ta có AB = AC nên tam giác cân."
    assert outcome.processed.student.attachments == []
    assert f"content/{job.job_id}/processed.json" in storage.objects


@pytest.mark.asyncio
async def test_image_with_text_becomes_page_markdown() -> None:
    png = _png_bytes()
    storage = InMemoryObjectStorage({"answers/img.png": png})
    attachment = _image_attachment("answers/img.png")
    ocr = ScriptedOcr()
    ocr.image_results.append(
        MathpixImageResult(
            text="AB = AC",
            latex="AB = AC",
            confidence=0.91,
            line_data=(
                MathpixImageLine(
                    line_type="text",
                    text="AB = AC",
                    latex=None,
                    confidence=0.91,
                    polygon=((4, 4), (40, 4), (40, 12), (4, 12)),
                ),
            ),
        )
    )

    outcome = await _pipeline(storage, ocr).run(_job(attachments=[attachment]))
    processed = outcome.processed.student.attachments[0]

    assert isinstance(processed, ProcessedFileAttachment)
    assert processed.kind == "image"
    assert processed.status == AttachmentProcessingStatus.READY
    assert processed.mmd == "AB = AC"
    assert processed.figures == []
    assert "blocks" not in processed.model_dump(by_alias=True)
    assert ocr.image_calls == 1
    assert outcome.processed.processing_version == "content-process-v2"


@pytest.mark.asyncio
async def test_image_with_handwriting_and_diagram_crops_from_original() -> None:
    png = _png_bytes(160, 120)
    storage = InMemoryObjectStorage({"answers/geo.png": png})
    attachment = _image_attachment("answers/geo.png")
    ocr = ScriptedOcr()
    ocr.image_results.append(
        MathpixImageResult(
            text="Tam giac ABC\n\nSuy ra AB = AC",
            latex=None,
            confidence=0.8,
            line_data=(
                MathpixImageLine(
                    line_type="text",
                    text="Tam giac ABC",
                    latex=None,
                    confidence=0.8,
                    polygon=((5, 5), (50, 5), (50, 14), (5, 14)),
                ),
                MathpixImageLine(
                    line_type="diagram",
                    text=None,
                    latex=None,
                    confidence=None,
                    polygon=((20, 30), (90, 30), (90, 90), (20, 90)),
                ),
                MathpixImageLine(
                    line_type="text",
                    text="Suy ra AB = AC",
                    latex=None,
                    confidence=0.7,
                    polygon=((5, 100), (80, 100), (80, 110), (5, 110)),
                ),
            ),
        )
    )

    outcome = await _pipeline(storage, ocr).run(
        _job(text="xem hinh", attachments=[attachment])
    )
    image = outcome.processed.student.attachments[0]
    assert isinstance(image, ProcessedFileAttachment)
    assert image.kind == "image"
    assert image.mmd == "Tam giac ABC\n\nSuy ra AB = AC\n\n![](diagram_01.png)"
    assert len(image.figures) == 1
    assert image.figures[0].filename == "diagram_01.png"
    assert image.figures[0].file.key.endswith(".png")
    assert image.figures[0].file.key in storage.objects
    dumped = image.model_dump(mode="json", by_alias=True)
    assert "blocks" not in dumped
    assert "polygon" not in dumped
    assert storage.objects["answers/geo.png"] == png


@pytest.mark.asyncio
async def test_mixed_attachments_keep_file_order_and_inner_sequence() -> None:
    png = _png_bytes()
    storage = InMemoryObjectStorage(
        {"answers/img.png": png, "answers/work.pdf": b"%PDF-1.4 fake"}
    )
    image = _image_attachment("answers/img.png", order_index=0)
    pdf = _pdf_attachment("answers/work.pdf", order_index=1)
    ocr = ScriptedOcr()
    ocr.image_results.append(
        MathpixImageResult(
            text="line a",
            latex=None,
            confidence=0.6,
            line_data=(
                MathpixImageLine(
                    line_type="text",
                    text="line a",
                    latex=None,
                    confidence=0.6,
                    polygon=((1, 1), (8, 1), (8, 4), (1, 4)),
                ),
            ),
        )
    )
    ocr.document_results.append(
        MathpixDocumentContentResult(
            pdf_id="pdf-9",
            mmd="Intro\n![](fig_001.png)\nOutro",
            mmd_zip=b"zip",
            figures=(
                MathpixFigure(
                    filename="fig_001.png",
                    content=b"\x89PNG\r\n\x1a\nfig",
                    content_type="image/png",
                ),
            ),
        )
    )

    outcome = await _pipeline(storage, ocr).run(
        _job(text="phan viet", attachments=[pdf, image])
    )
    attachments = outcome.processed.student.attachments
    assert [item.order_index for item in attachments] == [0, 1]
    assert attachments[0].kind == "image"
    assert attachments[0].mmd == "line a"
    assert attachments[1].kind == "pdf"
    assert isinstance(attachments[1], ProcessedFileAttachment)
    assert attachments[1].mmd == "Intro\n![](fig_001.png)\nOutro"
    assert attachments[1].figures[0].filename == "fig_001.png"
    assert outcome.processed.student.text == "phan viet"


@pytest.mark.asyncio
async def test_image_without_diagram_still_ready() -> None:
    png = _png_bytes()
    storage = InMemoryObjectStorage({"answers/plain.png": png})
    attachment = _image_attachment("answers/plain.png")
    ocr = ScriptedOcr()
    ocr.image_results.append(
        MathpixImageResult(
            text="chi chu",
            latex=None,
            confidence=0.5,
            line_data=(
                MathpixImageLine(
                    line_type="text",
                    text="chi chu",
                    latex=None,
                    confidence=0.5,
                    polygon=((2, 2), (20, 2), (20, 8), (2, 8)),
                ),
            ),
        )
    )

    outcome = await _pipeline(storage, ocr).run(_job(attachments=[attachment]))
    image = outcome.processed.student.attachments[0]
    assert isinstance(image, ProcessedFileAttachment)
    assert image.status == AttachmentProcessingStatus.READY
    assert image.figures == []
    assert image.original.key == "answers/plain.png"
    assert image.mmd == "chi chu"


@pytest.mark.asyncio
async def test_mathpix_timeout_on_one_image_marks_ocr_failed_keeps_others() -> None:
    png = _png_bytes()
    storage = InMemoryObjectStorage(
        {"answers/bad.png": png, "answers/work.pdf": b"%PDF-1.4"}
    )
    image = _image_attachment("answers/bad.png", order_index=0)
    pdf = _pdf_attachment("answers/work.pdf", order_index=1)
    ocr = ScriptedOcr()
    ocr.image_results.append(RetryableJobError("Mathpix request timed out."))
    ocr.document_results.append(
        MathpixDocumentContentResult(
            pdf_id="ok",
            mmd="ok mmd",
            mmd_zip=b"",
            figures=(),
        )
    )

    outcome = await _pipeline(storage, ocr).run(
        _job(text="van giu", attachments=[image, pdf])
    )
    image_out, pdf_out = outcome.processed.student.attachments
    assert image_out.status == AttachmentProcessingStatus.OCR_FAILED
    assert image_out.original.key == "answers/bad.png"
    assert pdf_out.status == AttachmentProcessingStatus.READY
    assert isinstance(pdf_out, ProcessedFileAttachment)
    assert pdf_out.mmd == "ok mmd"
    assert outcome.processed.student.text == "van giu"
    assert outcome.processed_ref.key.endswith("processed.json")
    statuses = {
        item.attachment_id: item.status for item in outcome.attachment_summaries
    }
    assert statuses[image.attachment_id] == AttachmentProcessingStatus.OCR_FAILED
    assert statuses[pdf.attachment_id] == AttachmentProcessingStatus.READY


def test_compose_mmd_appends_missing_figure_tags() -> None:
    figures = [
        ProcessedFigure(
            filename="diagram_01.png",
            file=ObjectStorageReference(key="crops/diagram_01.png"),
        )
    ]
    assert compose_mmd_with_figures("Tam giac ABC", figures) == (
        "Tam giac ABC\n\n![](diagram_01.png)"
    )
    already = "Tam giac ABC\n\n![](diagram_01.png)"
    assert compose_mmd_with_figures(already, figures) == already
    assert compose_mmd_with_figures("", figures) == "![](diagram_01.png)"


@pytest.mark.asyncio
async def test_extract_teacher_reference_persists_artifact_and_loads() -> None:
    storage = InMemoryObjectStorage()
    ocr = ScriptedOcr()
    pipeline = _pipeline(storage, ocr)

    job_id = uuid4()
    assignment_id = uuid4()
    question_id = uuid4()
    req = ExtractTeacherReferenceRequest(
        job_id=job_id,
        assignment_id=assignment_id,
        question_id=question_id,
        reference_version=1,
        teacher_reference=SourceAnswer(text="Lời giải mẫu chuẩn", attachments=[]),
    )

    res = await pipeline.extract_teacher_reference(req)
    assert res.status == "ready"
    assert res.raw_solution == "Lời giải mẫu chuẩn"
    assert res.processed.key == f"content/{job_id}/teacher-reference.json"

    loaded = await pipeline.load_teacher_reference(job_id)
    assert loaded is not None
    assert loaded.job_id == job_id
    assert loaded.raw_solution == "Lời giải mẫu chuẩn"
    assert loaded.reference_version == 1
