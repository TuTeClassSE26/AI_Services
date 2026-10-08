"""Merge extractor blocks and Pix2Tex assignments into DocumentBlock list."""

from __future__ import annotations

import logging
from collections import defaultdict
from uuid import UUID, uuid5

from app.core.exceptions import PermanentJobError
from app.schemas.exam_imports import Candidate, CandidateSource, DocumentBlock
from app.services.exam_import.exam_document_extractor import (
    EXTRA_CANDIDATES_METADATA_KEY,
)
from app.services.exam_import_stages import (
    ExtractedBlock,
    FormulaCandidateAssignment,
    RawExtraction,
)

logger = logging.getLogger(__name__)

_BLOCK_ID_NAMESPACE = UUID("6ba7b811-9dad-11d1-80b4-00c04fd430c8")
_CANDIDATE_SOURCE_ORDER = {
    CandidateSource.MATHPIX: 0,
    CandidateSource.OMML: 1,
    CandidateSource.PIX2TEX: 2,
    CandidateSource.AZURE: 3,
}


class DefaultDocumentNormalizer:
    """Map RawExtraction plus formula OCR into provider-neutral DocumentBlock[].

    ``block_id`` is uuid5 of the extractor ``source_id`` so the same input
    yields the same id. All candidates are kept. Display order is Mathpix,
    then OMML, then Pix2Tex, then Azure, then any other source.
    """

    async def normalize(
        self,
        extraction: RawExtraction,
        formula_candidates: list[FormulaCandidateAssignment],
    ) -> list[DocumentBlock]:
        """Normalize extraction blocks for risk and structure stages.

        Args:
            extraction: Provider-neutral extractor output.
            formula_candidates: Pix2Tex assignments keyed by ``source_id``.

        Returns:
            One DocumentBlock per extracted block, in extractor order.

        Raises:
            PermanentJobError: Extraction contains no blocks.
        """
        if not extraction.blocks:
            logger.error("Document normalization failed reason=%s", "empty_extraction")
            raise PermanentJobError("Cannot normalize an empty extraction.")

        extras = _assignments_by_source_id(formula_candidates, extraction.blocks)
        blocks = [
            _to_document_block(block, extras.get(block.source_id, ()))
            for block in extraction.blocks
        ]
        candidate_count = sum(len(block.candidates) for block in blocks)
        logger.info(
            "Document normalization produced blocks=%s formula_assignments=%s "
            "candidates=%s",
            len(blocks),
            len(formula_candidates),
            candidate_count,
        )
        return blocks


def _assignments_by_source_id(
    formula_candidates: list[FormulaCandidateAssignment],
    blocks: tuple[ExtractedBlock, ...],
) -> dict[str, tuple[Candidate, ...]]:
    known_ids = {block.source_id for block in blocks}
    grouped: dict[str, list[Candidate]] = defaultdict(list)
    for assignment in formula_candidates:
        if assignment.source_block_id not in known_ids:
            logger.warning(
                "Ignoring Pix2Tex assignment for unknown source_id=%s",
                assignment.source_block_id,
            )
            continue
        grouped[assignment.source_block_id].append(assignment.candidate)
    return {key: tuple(value) for key, value in grouped.items()}


def _to_document_block(
    block: ExtractedBlock,
    extra_candidates: tuple[Candidate, ...],
) -> DocumentBlock:
    candidates: list[Candidate] = []
    if block.candidate is not None:
        candidates.append(block.candidate)
    candidates.extend(_metadata_extra_candidates(block))
    candidates.extend(extra_candidates)
    candidates = _ordered_candidates(candidates)
    metadata = dict(block.metadata)
    metadata.pop(EXTRA_CANDIDATES_METADATA_KEY, None)
    metadata["source_id"] = block.source_id
    return DocumentBlock(
        block_id=uuid5(_BLOCK_ID_NAMESPACE, block.source_id),
        page_number=block.page_number,
        block_type=block.kind,
        bbox=block.bbox,
        text=block.text,
        candidates=candidates,
        metadata=metadata,
    )


def _metadata_extra_candidates(block: ExtractedBlock) -> list[Candidate]:
    raw = block.metadata.get(EXTRA_CANDIDATES_METADATA_KEY) or ()
    extras: list[Candidate] = []
    for item in raw:
        if isinstance(item, Candidate):
            extras.append(item)
            continue
        extras.append(Candidate.model_validate(item))
    return extras


def _ordered_candidates(candidates: list[Candidate]) -> list[Candidate]:
    return sorted(candidates, key=_candidate_source_rank)


def _candidate_source_rank(candidate: Candidate) -> int:
    source = candidate.source
    if isinstance(source, str):
        try:
            source = CandidateSource(source)
        except ValueError:
            return 9
    return _CANDIDATE_SOURCE_ORDER.get(source, 9)
