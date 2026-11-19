"""Extract student answer images into the public OCR transport schema."""

import logging

from app.clients.mathpix_client import MathpixClient
from app.core.exceptions import (
    ExternalServiceError,
    JobValidationError,
    PermanentJobError,
    RetryableJobError,
)
from app.schemas.essay_grading import ExtractedStudentStep
from app.schemas.student_ocr import StudentOcrExtraction

logger = logging.getLogger(__name__)


async def extract_student_answer(
    image_url: str | None,
    image_base64: str | None,
    mathpix: MathpixClient,
) -> StudentOcrExtraction:
    """Download/decode an image and extract text; raise typed errors on failure."""
    import base64

    import httpx

    if not image_url and not image_base64:
        raise JobValidationError("Either image_url or image_base64 must be provided.")

    image_bytes = b""

    try:
        if image_base64:
            base64_data = image_base64
            if "," in base64_data:
                base64_data = base64_data.split(",", 1)[1]
            image_bytes = base64.b64decode(base64_data, validate=True)
        elif image_url:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(image_url)
                resp.raise_for_status()
                image_bytes = resp.content
    except (ValueError, httpx.HTTPError) as error:
        raise JobValidationError("Unable to load the student answer image") from error

    # Gọi Mathpix OCR client nếu đã cấu hình key, hoặc LLM Vision fallback
    raw_text = ""
    steps: list[ExtractedStudentStep] = []
    confidence = 0.95

    try:
        # Process image using Mathpix
        result = await mathpix.process_image(image_bytes)
        raw_text = result.text or result.latex or ""

        if not raw_text.strip():
            raise ValueError(
                "Không nhận diện được nội dung chữ/công thức từ hình ảnh bài nộp."
            )

        # Segment into lines
        lines = [line.strip() for line in raw_text.split("\n") if line.strip()]
        calc_confidence = (
            0.95 if result.confidence is None else float(result.confidence)
        )
        for idx, line in enumerate(lines):
            steps.append(
                ExtractedStudentStep(
                    step_index=idx + 1,
                    raw_text=line,
                    latex_content=line if "$" in line else None,
                    confidence=calc_confidence,
                )
            )
        confidence = calc_confidence
    except (ValueError, PermanentJobError) as error:
        # Ảnh mờ/trống/không đọc được: lỗi của dữ liệu đầu vào, không phải lỗi server.
        raise JobValidationError(
            "Không đọc được nội dung từ ảnh bài làm. "
            "Hãy chụp lại rõ nét, đủ sáng và đúng chiều."
        ) from error
    except RetryableJobError as error:
        raise ExternalServiceError("OCR service temporarily unavailable") from error

    return StudentOcrExtraction(
        status="success",
        raw_text=raw_text,
        latex_content=raw_text if "$" in raw_text else None,
        confidence=confidence,
        student_steps=steps,
    )
