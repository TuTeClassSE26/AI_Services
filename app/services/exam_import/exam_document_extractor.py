"""Route PDF/DOCX extraction and attach OMML candidates onto Azure layout."""

from __future__ import annotations

import logging

from app.schemas.exam_imports import BlockType, CandidateSource, SourceDocumentType
from app.services.exam_import.docx_extractor import DocxExtractor
from app.services.exam_import_stages import (
    DocumentExtractor,
    ExtractedBlock,
    PreviewDocument,
    RawExtraction,
    SourceDocument,
)

logger = logging.getLogger(__name__)

EXTRA_CANDIDATES_METADATA_KEY = "extra_candidates"


class ExamImportDocumentExtractor:
    """Use Azure layout for preview bbox; enrich DOCX formulas with OMML.

    PDF jobs return Azure blocks unchanged. DOCX jobs keep Azure as the layout
    source so every highlight uses canonical preview coordinates, then zip
    OMML formulas onto Azure formula regions in reading order.

    Args:
        azure: Layout extractor for the canonical PDF preview.
        docx: OOXML extractor; unused for PDF sources.
    """

    def __init__(
        self,
        azure: DocumentExtractor,
        docx: DocumentExtractor | None = None,
    ) -> None:
        self._azure = azure
        self._docx = docx if docx is not None else DocxExtractor()

    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
    ) -> RawExtraction:
        """Extract merged provider-neutral blocks.

        Args:
            source: Original upload (PDF or DOCX).
            preview: Canonical preview Azure reads for bbox.

        Returns:
            RawExtraction whose formula blocks may carry OMML plus Azure
            candidates in metadata.
        """
        azure_extraction = await self._azure.extract(source, preview)
        if source.source_type != SourceDocumentType.DOCX:
            logger.info(
                "Document extraction used Azure only source_type=%s blocks=%s",
                source.source_type,
                len(azure_extraction.blocks),
            )
            return azure_extraction

        docx_extraction = await self._docx.extract(source, preview)
        merged = _merge_omml_onto_azure(
            azure_extraction,
            docx_extraction,
            preview_page_count=preview.page_count,
        )
        logger.info(
            "Document extraction merged Azure and DOCX azure_blocks=%s "
            "docx_blocks=%s merged_blocks=%s",
            len(azure_extraction.blocks),
            len(docx_extraction.blocks),
            len(merged.blocks),
        )
        return merged


def _merge_omml_onto_azure(
    azure_extraction: RawExtraction,
    docx_extraction: RawExtraction,
    *,
    preview_page_count: int,
) -> RawExtraction:
    omml_formulas = [
        block
        for block in docx_extraction.blocks
        if block.kind == BlockType.FORMULA and _is_omml_formula(block)
    ]
    omml_iter = iter(omml_formulas)
    merged: list[ExtractedBlock] = []
    matched = 0
    for block in azure_extraction.blocks:
        if block.kind != BlockType.FORMULA:
            merged.append(block)
            continue
        omml = next(omml_iter, None)
        if omml is None:
            merged.append(block)
            continue
        merged.append(_attach_omml(block, omml))
        matched += 1

    leftover = list(omml_iter)
    for omml in leftover:
        page_number = min(max(omml.page_number, 1), preview_page_count)
        logger.warning(
            "OMML formula has no Azure region source_id=%s page_number=%s",
            omml.source_id,
            page_number,
        )
        merged.append(
            omml.model_copy(update={"page_number": page_number, "bbox": None})
        )

    logger.info(
        "OMML merge matched=%s leftover=%s azure_formulas=%s",
        matched,
        len(leftover),
        sum(1 for block in azure_extraction.blocks if block.kind == BlockType.FORMULA),
    )
    metadata = dict(azure_extraction.metadata)
    metadata["omml_matched"] = matched
    metadata["omml_unmatched"] = len(leftover)
    return RawExtraction(blocks=tuple(merged), metadata=metadata)


def _is_omml_formula(block: ExtractedBlock) -> bool:
    candidate = block.candidate
    if candidate is None:
        return False
    return candidate.source == CandidateSource.OMML or candidate.source == "omml"


def _attach_omml(
    azure_block: ExtractedBlock, omml_block: ExtractedBlock
) -> ExtractedBlock:
    extra: list[object] = []
    if azure_block.candidate is not None:
        extra.append(azure_block.candidate.model_dump(mode="json"))
    metadata = dict(azure_block.metadata)
    metadata[EXTRA_CANDIDATES_METADATA_KEY] = extra
    text = omml_block.text if omml_block.text else azure_block.text
    return azure_block.model_copy(
        update={
            "candidate": omml_block.candidate,
            "text": text,
            "metadata": metadata,
        }
    )
