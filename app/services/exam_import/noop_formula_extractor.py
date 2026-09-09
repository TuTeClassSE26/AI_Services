"""Formula extractor that adds no extra candidates (Mathpix already has LaTeX)."""

from __future__ import annotations

import logging

from app.services.exam_import_stages import (
    FormulaCandidateAssignment,
    PreviewDocument,
    RawExtraction,
    SourceDocument,
)

logger = logging.getLogger(__name__)


class NoOpFormulaExtractor:
    """Skip Pix2Tex / crop when OCR already returned formula LaTeX."""

    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
        extraction: RawExtraction,
    ) -> list[FormulaCandidateAssignment]:
        del source, preview, extraction
        logger.info("NoOpFormulaExtractor: skipping formula OCR")
        return []
