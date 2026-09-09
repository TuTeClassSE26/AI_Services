"""Map Mathpix ``/v3/pdf`` output to provider-neutral RawExtraction."""

from __future__ import annotations

import logging
import re

from app.clients.mathpix_client import MathpixFigure, MathpixLine, MathpixPage
from app.core.exceptions import PermanentJobError
from app.schemas.exam_imports import (
    BlockType,
    BoundingBox,
    Candidate,
    CandidateSource,
)
from app.services.exam_import.azure_layout_extractor import normalize_polygon
from app.services.exam_import.markdown_math import (
    contains_latex_tabular,
    looks_like_gfm_table,
    markdown_image,
    markdown_tables_from_mmd,
    normalize_math_delimiters_outside_tables,
    splice_mmd_tables_into_text,
    wrap_undelimited_formula,
)
from app.services.exam_import.mathpix_processor import MathpixDocumentProcessor
from app.services.exam_import_stages import (
    ExtractedBlock,
    PreviewDocument,
    RawExtraction,
    SourceDocument,
)

logger = logging.getLogger(__name__)

_FORMULA_TYPES = frozenset({"math", "equation", "formula"})
_TABLE_TYPES = frozenset({"table"})
_IMAGE_TYPES = frozenset({"diagram", "figure", "image", "chart", "picture"})
_FIGURE_HINT = re.compile(r"hình vẽ|đồ thị|hình bên|figure|graph", re.IGNORECASE)
_PLACEHOLDER_TEXT = {
    BlockType.IMAGE: "[image]",
    BlockType.TABLE: "[table]",
    BlockType.FORMULA: "[formula]",
}


class MathpixLayoutExtractor:
    """Extract text, formulas, tables, and figures from Mathpix lines + zip.

    Bounding boxes are normalized to the Mathpix page in the range 0..1 so they
    match the canonical preview produced for the same Mathpix geometry.

    Args:
        processor: Shared Mathpix processor (submit once per job).
    """

    def __init__(self, processor: MathpixDocumentProcessor) -> None:
        self._processor = processor

    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
    ) -> RawExtraction:
        """Extract provider-neutral blocks from the original source bytes.

        Args:
            source: Original uploaded bytes sent to Mathpix.
            preview: Canonical preview; page count is used as an upper bound.

        Returns:
            RawExtraction whose blocks reference Mathpix page numbers.

        Raises:
            PermanentJobError: Mathpix returned no usable blocks.
        """
        del preview
        result = await self._processor.process(source)
        blocks = _blocks_from_result(result.pages, result.figures, result.mmd)
        if not blocks:
            raise PermanentJobError("Mathpix returned no usable blocks.")

        logger.info(
            "Mathpix layout extraction produced blocks=%s page_count=%s figures=%s",
            len(blocks),
            len(result.pages),
            len(result.figures),
        )
        return RawExtraction(
            blocks=tuple(blocks),
            metadata={
                "page_count": len(result.pages),
                "source_file_name": source.file_name,
                "mathpix_pdf_id": result.pdf_id,
            },
        )


def _blocks_from_result(
    pages: tuple[MathpixPage, ...],
    figures: tuple[MathpixFigure, ...],
    mmd: str = "",
) -> list[ExtractedBlock]:
    blocks: list[ExtractedBlock] = []
    used_figure_names: set[str] = set()
    for page in pages:
        for index, line in enumerate(page.lines):
            if line.conversion_output is False:
                continue
            block = _block_from_line(line, page, index)
            if block is None:
                continue
            figure_name = _figure_name_for_line(line, figures)
            if figure_name is not None:
                used_figure_names.add(figure_name)
                block.metadata["figure_filename"] = figure_name
                if block.kind is BlockType.IMAGE:
                    _set_block_text(block, markdown_image(figure_name))
            blocks.append(block)

    _apply_mmd_tables(blocks, mmd)
    _attach_leftover_figures(blocks, figures, used_figure_names)
    return blocks


def _block_from_line(
    line: MathpixLine,
    page: MathpixPage,
    index: int,
) -> ExtractedBlock | None:
    block_type = _block_type_for_line(line)
    raw_text = line.text_display or line.text
    text = _normalize_block_text(raw_text, block_type)
    if not text and block_type is BlockType.TEXT:
        logger.warning(
            "Skipping Mathpix text line without content page_number=%s index=%s",
            page.page_number,
            index,
        )
        return None
    bbox = normalize_polygon(line.polygon, page.width, page.height)
    candidate_value = text if text else _PLACEHOLDER_TEXT.get(block_type, "[block]")
    return ExtractedBlock(
        source_id=f"mathpix-{page.page_number}-{index}-{line.line_id}",
        page_number=page.page_number,
        kind=block_type,
        bbox=bbox,
        text=text,
        candidate=Candidate(
            source=CandidateSource.MATHPIX,
            value=candidate_value,
            confidence=line.confidence,
        ),
        metadata={
            "mathpix_type": line.line_type,
            "mathpix_subtype": line.subtype,
        },
    )


def _normalize_block_text(text: str | None, block_type: BlockType) -> str | None:
    if not text:
        return text
    if block_type is BlockType.TABLE or contains_latex_tabular(text):
        return text
    if block_type is BlockType.FORMULA:
        return wrap_undelimited_formula(text)
    return normalize_math_delimiters_outside_tables(text)


def _is_table_content_target(block: ExtractedBlock) -> bool:
    if block.kind is BlockType.TABLE:
        return True
    return contains_latex_tabular(block.text)


def _apply_mmd_tables(blocks: list[ExtractedBlock], mmd: str) -> None:
    """Overlay GFM tables from ``result.mmd`` onto layout TABLE blocks.

    ``lines.json`` supplies type/bbox/order. Cell markup is copied verbatim
    from ``.mmd``; leftover LaTeX tabular is never regex-converted.
    """
    tables = markdown_tables_from_mmd(mmd)
    used = 0
    last_table_index = -1
    for index, block in enumerate(blocks):
        text = block.text or ""
        if contains_latex_tabular(text):
            new_text, used = splice_mmd_tables_into_text(text, tables, used)
            if looks_like_gfm_table(new_text.strip()):
                new_text = new_text.strip()
                block.kind = BlockType.TABLE
            else:
                new_text = normalize_math_delimiters_outside_tables(new_text)
            _set_block_text(block, new_text)
            last_table_index = index
            if contains_latex_tabular(new_text):
                logger.warning(
                    "Mathpix TABLE block has no matching result.mmd table; "
                    "leaving original text source_id=%s",
                    block.source_id,
                )
            continue
        if block.kind is BlockType.TABLE and used < len(tables):
            _set_block_text(block, tables[used])
            used += 1
            last_table_index = index
            continue
        if _is_table_content_target(block):
            last_table_index = index

    extras = tables[used:]
    if extras:
        insert_at = last_table_index + 1 if last_table_index >= 0 else len(blocks)
        page_number = blocks[insert_at - 1].page_number if insert_at > 0 else 1
        for offset, table in enumerate(extras):
            blocks.insert(
                insert_at + offset,
                ExtractedBlock(
                    source_id=f"mathpix-mmd-table-{offset}",
                    page_number=page_number,
                    kind=BlockType.TABLE,
                    bbox=None,
                    text=table,
                    candidate=Candidate(
                        source=CandidateSource.MATHPIX,
                        value=table,
                        confidence=None,
                    ),
                    metadata={"table_source": "result.mmd"},
                ),
            )
            logger.info("Inserted extra GFM table from result.mmd offset=%s", offset)

    for index, block in enumerate(blocks):
        if block.kind is not BlockType.TABLE or not contains_latex_tabular(block.text):
            continue
        if index == 0:
            continue
        previous = blocks[index - 1].text or ""
        if markdown_tables_from_mmd(previous):
            logger.info(
                "Dropping duplicate latex tabular after GFM overlay source_id=%s",
                block.source_id,
            )
            _set_block_text(block, "")


def _attach_leftover_figures(
    blocks: list[ExtractedBlock],
    figures: tuple[MathpixFigure, ...],
    used_figure_names: set[str],
) -> None:
    leftover = [figure for figure in figures if figure.filename not in used_figure_names]
    if not leftover:
        return
    unmatched = [
        block
        for block in blocks
        if block.kind is BlockType.IMAGE and not block.metadata.get("figure_filename")
    ]
    for block, figure in zip(unmatched, leftover, strict=False):
        image_markdown = markdown_image(figure.filename)
        block.metadata["figure_filename"] = figure.filename
        _set_block_text(block, image_markdown)
        used_figure_names.add(figure.filename)
        logger.info(
            "Attached leftover Mathpix figure to unmatched image block filename=%s",
            figure.filename,
        )
    remaining = [figure for figure in leftover if figure.filename not in used_figure_names]
    for offset, figure in enumerate(remaining):
        insert_at = _index_after_figure_hint(blocks)
        if insert_at is None:
            logger.info(
                "Skipping leftover Mathpix figure without image line filename=%s",
                figure.filename,
            )
            continue
        image_markdown = markdown_image(figure.filename)
        blocks.insert(
            insert_at,
            ExtractedBlock(
                source_id=f"mathpix-fig-{offset}-{figure.filename}",
                page_number=blocks[insert_at - 1].page_number,
                kind=BlockType.IMAGE,
                bbox=None,
                text=image_markdown,
                candidate=Candidate(
                    source=CandidateSource.MATHPIX,
                    value=image_markdown,
                    confidence=None,
                ),
                metadata={"figure_filename": figure.filename},
            ),
        )
        used_figure_names.add(figure.filename)


def _index_after_figure_hint(blocks: list[ExtractedBlock]) -> int | None:
    insert_at: int | None = None
    for index, block in enumerate(blocks):
        if block.kind is BlockType.TEXT and block.text and _FIGURE_HINT.search(block.text):
            insert_at = index + 1
    return insert_at


def _set_block_text(block: ExtractedBlock, text: str) -> None:
    block.text = text
    if block.candidate is not None:
        block.candidate = block.candidate.model_copy(update={"value": text})


def _block_type_for_line(line: MathpixLine) -> BlockType:
    type_name = line.line_type.strip().lower()
    subtype = (line.subtype or "").strip().lower()
    tokens = {type_name, subtype}
    if tokens & _FORMULA_TYPES:
        return BlockType.FORMULA
    if tokens & _TABLE_TYPES:
        return BlockType.TABLE
    if tokens & _IMAGE_TYPES:
        return BlockType.IMAGE
    return BlockType.TEXT


def _figure_name_for_line(
    line: MathpixLine,
    figures: tuple[MathpixFigure, ...],
) -> str | None:
    haystack = " ".join(part for part in (line.text_display, line.text) if part)
    if not haystack:
        return None
    for figure in figures:
        if not figure.filename:
            continue
        basename = figure.filename.replace("\\", "/").rsplit("/", 1)[-1]
        stem = basename.rsplit(".", 1)[0]
        if figure.filename in haystack or basename in haystack or (stem and stem in haystack):
            return figure.filename
    return None
