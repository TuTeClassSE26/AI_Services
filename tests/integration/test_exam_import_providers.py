"""Optional live-provider smoke. Default pytest skips this marker."""

from __future__ import annotations

import os

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.requires_providers]


def _provider_env_ready() -> bool:
    required = (
        "OPENAI_API_KEY",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_REGION",
        "AWS_S3_BUCKET",
    )
    if not all(os.getenv(name) for name in required):
        return False
    if os.getenv("EXAM_IMPORT_OCR_PROVIDER", "mathpix") == "azure":
        return bool(
            os.getenv("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
            and os.getenv("AZURE_DOCUMENT_INTELLIGENCE_API_KEY")
        )
    return bool(os.getenv("MATHPIX_APP_ID") and os.getenv("MATHPIX_APP_KEY"))


@pytest.mark.asyncio
async def test_real_provider_smoke_pdf_and_docx() -> None:
    if os.getenv("EXAM_IMPORT_RUN_PROVIDER_SMOKE") != "1":
        pytest.skip("Set EXAM_IMPORT_RUN_PROVIDER_SMOKE=1 to run paid-provider smoke")
    if not _provider_env_ready():
        pytest.skip("Provider env vars are not fully configured")

    from scripts.smoke_exam_import import run_smoke

    await run_smoke(timeout_seconds=180.0)
