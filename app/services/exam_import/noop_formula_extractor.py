"""Formula extractor that adds no extra candidates (Mathpix already has LaTeX)."""

from __future__ import annotations

import logging
from collections.abc import Mapping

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
        formula_crops_by_source_id: Mapping[str, bytes] | None = None,
    ) -> list[FormulaCandidateAssignment]:
        """Extract formula candidates from a document block."""
        del source, preview, extraction, formula_crops_by_source_id
        logger.info("NoOpFormulaExtractor: skipping formula OCR")
        return []
