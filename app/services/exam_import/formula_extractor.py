"""Attach Pix2Tex LaTeX candidates to formula blocks that lack OMML."""

from __future__ import annotations

import logging
from typing import Protocol

from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import BlockType, Candidate, CandidateSource
from app.services.exam_import_stages import (
    ExtractedBlock,
    FormulaCandidateAssignment,
    PreviewDocument,
    RawExtraction,
    SourceDocument,
)

logger = logging.getLogger(__name__)


class FormulaImageRecognizer(Protocol):
    """Minimal client surface required by Pix2TexFormulaExtractor."""

    async def recognize(self, image_bytes: bytes) -> str: ...


class Pix2TexFormulaExtractor:
    """OCR formula regions that do not already have a valid OMML candidate.

    Azure formula blocks still go through Pix2Tex so later risk rules can
    detect source conflict. Day 3 sends the full page image; bbox crop is
    AI-K04.

    Args:
        client: Injected Pix2Tex-style recognizer.
    """

    def __init__(self, client: FormulaImageRecognizer) -> None:
        self._client = client

    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
        extraction: RawExtraction,
    ) -> list[FormulaCandidateAssignment]:
        """Produce Pix2Tex assignments keyed by extractor ``source_id``.

        Args:
            source: Original document; unused beyond the stage contract.
            preview: Canonical preview whose ``page_images`` feed OCR.
            extraction: Blocks from Azure or DOCX extractors.

        Returns:
            Assignments for formula blocks that Pix2Tex could read.

        Raises:
            RetryableJobError: Propagated from the recognizer on timeout.
            PermanentJobError: Propagated when the recognizer rejects input.
        """
        del source
        assignments: list[FormulaCandidateAssignment] = []
        for block in extraction.blocks:
            assignment = await self._assignment_for_block(block, preview)
            if assignment is not None:
                assignments.append(assignment)
        logger.info(
            "Pix2Tex formula extraction produced assignments=%s blocks=%s",
            len(assignments),
            len(extraction.blocks),
        )
        return assignments

    async def _assignment_for_block(
        self,
        block: ExtractedBlock,
        preview: PreviewDocument,
    ) -> FormulaCandidateAssignment | None:
        if block.kind != BlockType.FORMULA:
            return None
        if _has_omml_candidate(block):
            return None

        image = _page_image(preview, block.page_number)
        if image is None:
            logger.warning(
                "Skipping Pix2Tex missing page image source_id=%s page_number=%s",
                block.source_id,
                block.page_number,
            )
            return None

        try:
            latex = await self._client.recognize(image)
        except (PermanentJobError, RetryableJobError):
            raise
        except Exception as error:
            logger.warning(
                "Pix2Tex recognizer failed source_id=%s error_type=%s",
                block.source_id,
                type(error).__name__,
            )
            raise RetryableJobError(
                "Pix2Tex recognition failed transiently."
            ) from error

        if not latex:
            logger.warning(
                "Pix2Tex returned empty LaTeX source_id=%s",
                block.source_id,
            )
            return None
        return FormulaCandidateAssignment(
            source_block_id=block.source_id,
            candidate=Candidate(source=CandidateSource.PIX2TEX, value=latex),
        )


def _has_omml_candidate(block: ExtractedBlock) -> bool:
    candidate = block.candidate
    if candidate is None:
        return False
    return candidate.source == CandidateSource.OMML or candidate.source == "omml"


def _page_image(preview: PreviewDocument, page_number: int) -> bytes | None:
    index = page_number - 1
    if index < 0 or index >= len(preview.page_images):
        return None
    image = preview.page_images[index]
    return image or None
