"""Canonical preview for the Mathpix exam-import path.

PDF sources keep the original bytes (same as ``PdfPreviewGenerator``).
Office sources are not converted with LibreOffice; page images are built from
Mathpix geometry so 0..1 bboxes stay aligned with the preview the FE shows.
"""

from __future__ import annotations

import asyncio
import io
import logging
from collections.abc import Sequence

import pymupdf
from PIL import Image, ImageDraw, ImageFont

from app.clients.mathpix_client import MathpixDocumentResult, MathpixFigure, MathpixPage
from app.core.exceptions import PermanentJobError
from app.schemas.exam_imports import SourceDocumentType
from app.services.exam_import.mathpix_processor import MathpixDocumentProcessor
from app.services.exam_import.preview_generator import PdfPreviewGenerator
from app.services.exam_import_stages import PreviewDocument, SourceDocument

logger = logging.getLogger(__name__)

_PAGE_IMAGE_NAMES = ("page", "pages")


class MathpixPreviewGenerator:
    """Produce a canonical preview that matches Mathpix page coordinates.

    Args:
        processor: Shared Mathpix processor used for office-file geometry.
        pdf_generator: PDF passthrough/renderer reused for ``SourceDocumentType.PDF``.
    """

    def __init__(
        self,
        processor: MathpixDocumentProcessor,
        pdf_generator: PdfPreviewGenerator | None = None,
    ) -> None:
        self._processor = processor
        self._pdf_generator = pdf_generator or PdfPreviewGenerator()

    async def generate(self, source: SourceDocument) -> PreviewDocument:
        """Generate preview from the original PDF or from Mathpix page geometry."""
        if source.source_type is SourceDocumentType.PDF:
            return await self._pdf_generator.generate(source)

        result = await self._processor.process(source)
        return await asyncio.to_thread(build_preview_from_mathpix, result)


def build_preview_from_mathpix(result: MathpixDocumentResult) -> PreviewDocument:
    """Build ``preview.pdf`` + page PNGs from Mathpix pages and zip images."""
    if not result.pages:
        raise PermanentJobError("Mathpix returned no pages for preview generation.")

    page_images = _page_images_from_zip(result) or _render_pages(result)
    if not page_images:
        raise PermanentJobError("Could not build a Mathpix preview from page geometry.")
    pdf_content = _pdf_from_page_images(page_images)
    return PreviewDocument(
        pdf_content=pdf_content,
        page_count=len(page_images),
        page_images=tuple(page_images),
    )


def _page_images_from_zip(result: MathpixDocumentResult) -> list[bytes] | None:
    """Use zip images named like page_001.png when one image per page exists."""
    by_index: dict[int, MathpixFigure] = {}
    for figure in result.figures:
        page_number = _page_number_from_filename(figure.filename)
        if page_number is None:
            continue
        by_index[page_number] = figure
    if not by_index:
        return None
    expected = {page.page_number for page in result.pages}
    if expected <= set(by_index):
        return [by_index[page.page_number].content for page in result.pages]
    return None


def _page_number_from_filename(filename: str) -> int | None:
    lower = filename.lower()
    if not any(token in lower for token in _PAGE_IMAGE_NAMES):
        return None
    digits = "".join(character if character.isdigit() else " " for character in lower)
    parts = [part for part in digits.split() if part]
    if not parts:
        return None
    try:
        value = int(parts[-1])
    except ValueError:
        return None
    return value if value >= 1 else None


def _render_pages(result: MathpixDocumentResult) -> list[bytes]:
    figures_by_name = {figure.filename: figure for figure in result.figures}
    images: list[bytes] = []
    for page in result.pages:
        image = _render_page(page, figures_by_name)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        images.append(buffer.getvalue())
    return images


def _render_page(
    page: MathpixPage,
    figures_by_name: dict[str, MathpixFigure],
) -> Image.Image:
    width = max(int(page.width), 1)
    height = max(int(page.height), 1)
    canvas = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    for line in page.lines:
        box = _pixel_box(line.polygon, width, height)
        if box is None:
            continue
        figure = _matching_figure(line.text_display or line.text, figures_by_name)
        if figure is not None:
            _paste_figure(canvas, figure.content, box)
            continue
        text = (line.text_display or line.text or "").strip()
        if not text:
            continue
        x0, y0, _, _ = box
        draw.text((x0, y0), text[:500], fill="black", font=font)
    return canvas


def _matching_figure(
    haystack: str | None,
    figures_by_name: dict[str, MathpixFigure],
) -> MathpixFigure | None:
    if not haystack:
        return None
    for name, figure in figures_by_name.items():
        if name in haystack:
            return figure
    return None


def _paste_figure(
    canvas: Image.Image,
    content: bytes,
    box: tuple[int, int, int, int],
) -> None:
    x0, y0, x1, y1 = box
    target_width = max(x1 - x0, 1)
    target_height = max(y1 - y0, 1)
    try:
        figure = Image.open(io.BytesIO(content)).convert("RGB")
    except (OSError, ValueError):
        return
    figure = figure.resize((target_width, target_height))
    canvas.paste(figure, (x0, y0))


def _pixel_box(
    polygon: tuple[float, ...],
    page_width: int,
    page_height: int,
) -> tuple[int, int, int, int] | None:
    if len(polygon) < 4:
        return None
    xs = polygon[0::2]
    ys = polygon[1::2]
    if not xs or not ys:
        return None
    x0 = int(min(max(min(xs), 0), page_width - 1))
    y0 = int(min(max(min(ys), 0), page_height - 1))
    x1 = int(min(max(max(xs), x0 + 1), page_width))
    y1 = int(min(max(max(ys), y0 + 1), page_height))
    if x1 <= x0 or y1 <= y0:
        return None
    return x0, y0, x1, y1


def _pdf_from_page_images(page_images: Sequence[bytes]) -> bytes:
    document = pymupdf.open()
    try:
        for image_bytes in page_images:
            image = pymupdf.open(stream=image_bytes, filetype="png")
            try:
                page_rect = image[0].rect
                pdf_bytes = image.convert_to_pdf()
            finally:
                image.close()
            page_pdf = pymupdf.open("pdf", pdf_bytes)
            try:
                document.new_page(width=page_rect.width, height=page_rect.height)
                document[-1].show_pdf_page(document[-1].rect, page_pdf, 0)
            finally:
                page_pdf.close()
        return document.tobytes()
    finally:
        document.close()
