"""Route PDF/DOCX extraction and attach OMML candidates onto Azure layout."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from app.core.config import get_settings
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
_NEEDS_REVIEW_METADATA_KEY = "needs_review"
_CONTEXT_BLOCK_RADIUS = 2
_TOKEN_RE = re.compile(r"[a-z0-9]+", re.IGNORECASE)


class ExamImportDocumentExtractor:
    """Use Azure layout for preview bbox; enrich DOCX formulas with OMML.

    PDF jobs return Azure blocks unchanged. DOCX jobs keep Azure as the layout
    source so every highlight uses canonical preview coordinates. OMML is
    attached only when context on the same page is distinctive enough.
    Matching assigns bbox only; OMML stays the primary formula candidate.
    Reading order never matches on its own.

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


@dataclass(frozen=True, slots=True)
class _FormulaSite:
    block: ExtractedBlock
    order: int
    context: str
    page_rank: float


def _merge_omml_onto_azure(
    azure_extraction: RawExtraction,
    docx_extraction: RawExtraction,
    *,
    preview_page_count: int,
) -> RawExtraction:
    omml_sites = _formula_sites(docx_extraction.blocks, omml_only=True)
    azure_sites = _formula_sites(azure_extraction.blocks, omml_only=False)
    omml_to_azure = _match_omml_to_azure(omml_sites, azure_sites)
    azure_id_to_omml = {
        azure_sites[azure_index].block.source_id: omml_sites[omml_index].block
        for omml_index, azure_index in omml_to_azure.items()
    }
    matched_omml_ids = {
        omml_sites[omml_index].block.source_id for omml_index in omml_to_azure
    }

    merged: list[ExtractedBlock] = []
    matched = 0
    for block in azure_extraction.blocks:
        omml = azure_id_to_omml.get(block.source_id)
        if omml is None:
            merged.append(block)
            continue
        merged.append(_attach_omml(block, omml))
        matched += 1

    leftover = [
        site.block
        for site in omml_sites
        if site.block.source_id not in matched_omml_ids
    ]
    for omml in leftover:
        page_number = min(max(omml.page_number, 1), preview_page_count)
        logger.warning(
            "OMML formula has no Azure region reason=%s source_id=%s " "page_number=%s",
            "low_confidence_or_unmatched",
            omml.source_id,
            page_number,
        )
        metadata = dict(omml.metadata)
        metadata[_NEEDS_REVIEW_METADATA_KEY] = True
        merged.append(
            omml.model_copy(
                update={
                    "page_number": page_number,
                    "bbox": None,
                    "metadata": metadata,
                }
            )
        )

    logger.info(
        "OMML merge matched=%s leftover=%s azure_formulas=%s",
        matched,
        len(leftover),
        len(azure_sites),
    )
    metadata = dict(azure_extraction.metadata)
    metadata["omml_matched"] = matched
    metadata["omml_unmatched"] = len(leftover)
    return RawExtraction(blocks=tuple(merged), metadata=metadata)


def _formula_sites(
    blocks: tuple[ExtractedBlock, ...],
    *,
    omml_only: bool,
) -> list[_FormulaSite]:
    raw: list[tuple[int, ExtractedBlock]] = []
    for index, block in enumerate(blocks):
        if block.kind != BlockType.FORMULA:
            continue
        if omml_only and not _is_omml_formula(block):
            continue
        raw.append((index, block))
    per_page: dict[int, int] = {}
    for _index, block in raw:
        per_page[block.page_number] = per_page.get(block.page_number, 0) + 1
    seen_on_page: dict[int, int] = {}
    sites: list[_FormulaSite] = []
    for order, (index, block) in enumerate(raw):
        count = per_page[block.page_number]
        rank_index = seen_on_page.get(block.page_number, 0)
        seen_on_page[block.page_number] = rank_index + 1
        page_rank = rank_index / max(count - 1, 1)
        sites.append(
            _FormulaSite(
                block=block,
                order=order,
                context=_context_window(blocks, index),
                page_rank=page_rank,
            )
        )
    return sites


def _context_window(blocks: tuple[ExtractedBlock, ...], index: int) -> str:
    """Join nearby text blocks; not a single required heading like 'Cau 1'."""
    parts: list[str] = []
    start = max(0, index - _CONTEXT_BLOCK_RADIUS)
    end = min(len(blocks), index + _CONTEXT_BLOCK_RADIUS + 1)
    for cursor in range(start, end):
        if cursor == index:
            continue
        block = blocks[cursor]
        if block.kind == BlockType.TEXT and block.text:
            parts.append(_normalize_anchor(block.text))
    return " ".join(parts)


def _match_omml_to_azure(
    omml_sites: list[_FormulaSite],
    azure_sites: list[_FormulaSite],
) -> dict[int, int]:
    """Assign each Azure region at most once, globally by pair score.

    An OMML may claim its best Azure only when that score clears the
    threshold and the runner-up by ``margin``. Conflicting claims for the
    same Azure go to the higher pair score, not the larger gap, so a unique
    but weaker OMML cannot take a region another OMML scored higher.
    """
    settings = get_settings()
    min_score = settings.exam_import_omml_azure_min_score
    margin = settings.exam_import_omml_azure_margin
    omml_pages = {site.block.page_number for site in omml_sites}
    page_filter = len(omml_pages) > 1

    winners: list[tuple[int, int, float, float]] = []
    for omml_index, omml in enumerate(omml_sites):
        ranked: list[tuple[float, int]] = []
        for azure_index, azure in enumerate(azure_sites):
            ranked.append(
                (
                    _score_pair(omml, azure, page_filter=page_filter),
                    azure_index,
                )
            )
        ranked.sort(key=lambda item: item[0], reverse=True)
        if not ranked:
            continue
        best_score, best_azure = ranked[0]
        second_score = ranked[1][0] if len(ranked) > 1 else 0.0
        if best_score < min_score:
            continue
        if len(ranked) > 1 and best_score - second_score < margin:
            logger.warning(
                "OMML Azure match skipped reason=%s omml_source_id=%s "
                "best_score=%s second_score=%s",
                "ambiguous_context",
                omml.block.source_id,
                f"{best_score:.2f}",
                f"{second_score:.2f}",
            )
            continue
        winners.append((omml_index, best_azure, best_score, best_score - second_score))

    winners.sort(key=lambda item: (item[2], item[3]), reverse=True)
    used_azure: set[int] = set()
    used_omml: set[int] = set()
    matches: dict[int, int] = {}
    for omml_index, azure_index, _score, _gap in winners:
        if omml_index in used_omml or azure_index in used_azure:
            logger.warning(
                "OMML Azure match skipped reason=%s omml_source_id=%s",
                "azure_already_taken",
                omml_sites[omml_index].block.source_id,
            )
            continue
        matches[omml_index] = azure_index
        used_omml.add(omml_index)
        used_azure.add(azure_index)
    return matches


def _score_pair(
    omml: _FormulaSite,
    azure: _FormulaSite,
    *,
    page_filter: bool,
) -> float:
    if page_filter and omml.block.page_number != azure.block.page_number:
        return 0.0
    page_bonus = 0.25 if omml.block.page_number == azure.block.page_number else 0.0
    context_score = _jaccard(_tokens(omml.context), _tokens(azure.context))
    position_score = 0.0
    if omml.block.page_number == azure.block.page_number:
        # page_rank is 0..1 among formulas on that page only, never document-wide.
        position_score = 1.0 - abs(omml.page_rank - azure.page_rank)
    omml_latex = _normalize_anchor(_candidate_value(omml.block))
    azure_latex = _normalize_anchor(azure.block.text or _candidate_value(azure.block))
    latex_score = (
        1.0
        if omml_latex and azure_latex and omml_latex == azure_latex
        else _jaccard(_tokens(omml_latex), _tokens(azure_latex))
    )
    order_bonus = 0.05 if omml.order == azure.order else 0.0
    return (
        page_bonus
        + 0.45 * context_score
        + 0.25 * position_score
        + 0.15 * latex_score
        + order_bonus
    )


def _candidate_value(block: ExtractedBlock) -> str:
    if block.candidate is None:
        return ""
    return block.candidate.value


def _normalize_anchor(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold()).strip()


def _tokens(text: str) -> frozenset[str]:
    return frozenset(match.group(0).casefold() for match in _TOKEN_RE.finditer(text))


def _jaccard(left: frozenset[str], right: frozenset[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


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
