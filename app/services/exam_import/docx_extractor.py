"""Extract paragraphs, tables, images, and OMML formulas from a DOCX."""

from __future__ import annotations

import asyncio
import io
import logging
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections.abc import Callable
from typing import NoReturn

from app.core.config import get_settings
from app.core.exceptions import PermanentJobError
from app.schemas.exam_imports import (
    BlockType,
    Candidate,
    CandidateSource,
    SourceDocumentType,
)
from app.services.exam_import.omml_converter import omml_to_latex
from app.services.exam_import_stages import (
    ExtractedBlock,
    PreviewDocument,
    RawExtraction,
    SourceDocument,
)

logger = logging.getLogger(__name__)

_DOCUMENT_XML = "word/document.xml"
_IMAGE_PLACEHOLDER = "[image]"
_TABLE_PLACEHOLDER = "[table]"
_MATH_TAGS = frozenset({"oMath", "oMathPara"})
_ZIP_ENCRYPTED_FLAG = 0x1
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


class DocxExtractor:
    """Read OOXML from ``source.content`` into provider-neutral RawExtraction.

    Page numbers are clamped to the canonical preview. Bounding boxes are left
    unset until preview mapping (AI-K04). OMML becomes ``source=omml`` LaTeX
    when the subset converter succeeds.

    Raises:
        PermanentJobError: Source is not DOCX, the package is encrypted,
            corrupt, too large, the preview is empty, or no usable blocks
            are found.
    """

    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
    ) -> RawExtraction:
        """Extract blocks from a DOCX package.

        Args:
            source: Original uploaded bytes. Must be ``source_type=docx``.
            preview: Canonical preview used only to clamp ``page_number``.

        Returns:
            RawExtraction with text, table, image, and formula blocks.

        Raises:
            PermanentJobError: Invalid source type, encrypted/corrupt/too-large
                DOCX, empty preview, or empty document body.
        """
        if source.source_type != SourceDocumentType.DOCX:
            _fail_permanent(
                "Docx extractor only accepts DOCX sources.",
                reason="invalid_source_type",
                source_type=source.source_type,
                file_name=source.file_name,
            )
        if not preview.pdf_content or preview.page_count < 1:
            _fail_permanent(
                "Canonical preview is empty.",
                reason="empty_preview",
                page_count=preview.page_count,
            )
        if not source.content:
            _fail_permanent(
                "DOCX source is empty.",
                reason="empty_source",
                file_name=source.file_name,
            )
        max_source_bytes = get_settings().exam_import_docx_max_source_bytes
        if len(source.content) > max_source_bytes:
            _fail_permanent(
                "DOCX source exceeds the size limit.",
                reason="source_too_large",
                size_bytes=len(source.content),
                limit_bytes=max_source_bytes,
            )
        if source.content.startswith(_OLE_MAGIC):
            _fail_permanent(
                "DOCX is encrypted or password-protected.",
                reason="encrypted_docx",
            )

        root = await asyncio.to_thread(_parse_document_xml, source.content)
        body = _find_child(root, "body")
        if body is None:
            _fail_permanent(
                "DOCX is missing word/document.xml body.",
                reason="missing_document_body",
            )

        page_number = 1
        if page_number > preview.page_count:
            _fail_permanent(
                "Canonical preview page_count is invalid.",
                reason="invalid_preview_page_count",
                page_count=preview.page_count,
            )

        blocks: list[ExtractedBlock] = []
        for child in body:
            name = _local(child.tag)
            if name == "p":
                blocks.extend(_blocks_from_paragraph(child, page_number, len(blocks)))
            elif name == "tbl":
                blocks.extend(_blocks_from_table(child, page_number, len(blocks)))

        if not blocks:
            _fail_permanent(
                "DOCX contained no usable blocks.",
                reason="empty_body",
            )

        logger.info(
            "DOCX extraction produced blocks=%s preview_page_count=%s",
            len(blocks),
            preview.page_count,
        )
        return RawExtraction(
            blocks=tuple(blocks),
            metadata={
                "page_count": preview.page_count,
                "source_file_name": source.file_name,
            },
        )


def _fail_permanent(message: str, *, reason: str, **fields: object) -> NoReturn:
    extras = " ".join(f"{key}={value}" for key, value in fields.items())
    if extras:
        logger.error("DOCX extraction failed reason=%s %s", reason, extras)
    else:
        logger.error("DOCX extraction failed reason=%s", reason)
    raise PermanentJobError(message)


def _parse_document_xml(content: bytes) -> ET.Element:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if _DOCUMENT_XML not in archive.namelist():
                _fail_permanent(
                    "DOCX is missing word/document.xml.",
                    reason="missing_document_xml",
                )
            info = archive.getinfo(_DOCUMENT_XML)
            if info.flag_bits & _ZIP_ENCRYPTED_FLAG:
                _fail_permanent(
                    "DOCX is encrypted or password-protected.",
                    reason="encrypted_docx",
                )
            max_document_xml_bytes = (
                get_settings().exam_import_docx_max_document_xml_bytes
            )
            if info.file_size > max_document_xml_bytes:
                _fail_permanent(
                    "DOCX document.xml exceeds the uncompressed size limit.",
                    reason="document_xml_too_large",
                    uncompressed_bytes=info.file_size,
                    limit_bytes=max_document_xml_bytes,
                )
            xml_bytes = archive.read(_DOCUMENT_XML)
    except PermanentJobError:
        raise
    except RuntimeError as error:
        encrypted = "encrypt" in str(error).lower() or "password" in str(error).lower()
        reason = "encrypted_docx" if encrypted else "invalid_ooxml_package"
        logger.error(
            "DOCX extraction failed reason=%s error_type=%s",
            reason,
            type(error).__name__,
        )
        if encrypted:
            raise PermanentJobError(
                "DOCX is encrypted or password-protected."
            ) from error
        raise PermanentJobError(
            "DOCX is not a valid Office Open XML package."
        ) from error
    except (
        zipfile.BadZipFile,
        OSError,
        KeyError,
        NotImplementedError,
        zlib.error,
    ) as error:
        logger.error(
            "DOCX extraction failed reason=%s error_type=%s",
            "invalid_ooxml_package",
            type(error).__name__,
        )
        raise PermanentJobError(
            "DOCX is not a valid Office Open XML package."
        ) from error

    max_document_xml_bytes = get_settings().exam_import_docx_max_document_xml_bytes
    if len(xml_bytes) > max_document_xml_bytes:
        _fail_permanent(
            "DOCX document.xml exceeds the uncompressed size limit.",
            reason="document_xml_too_large",
            uncompressed_bytes=len(xml_bytes),
            limit_bytes=max_document_xml_bytes,
        )

    try:
        return ET.fromstring(xml_bytes)
    except ET.ParseError as error:
        logger.error(
            "DOCX extraction failed reason=%s error_type=%s",
            "malformed_document_xml",
            type(error).__name__,
        )
        raise PermanentJobError("DOCX document.xml is not well-formed XML.") from error


def _find_child(element: ET.Element, name: str) -> ET.Element | None:
    for child in element:
        if _local(child.tag) == name:
            return child
    return None


def _blocks_from_paragraph(
    paragraph: ET.Element,
    page_number: int,
    start_index: int,
) -> list[ExtractedBlock]:
    blocks: list[ExtractedBlock] = []
    text_parts: list[str] = []

    def flush_text() -> None:
        joined = "".join(text_parts).strip()
        text_parts.clear()
        if not joined:
            return
        blocks.append(
            _make_block(
                index=start_index + len(blocks),
                page_number=page_number,
                kind=BlockType.TEXT,
                text=joined,
                candidate=None,
            )
        )

    _walk_inline(paragraph, text_parts, flush_text, blocks, page_number, start_index)
    flush_text()
    return blocks


def _walk_inline(
    element: ET.Element,
    text_parts: list[str],
    flush_text: Callable[[], None],
    blocks: list[ExtractedBlock],
    page_number: int,
    start_index: int,
) -> None:
    for child in list(element):
        name = _local(child.tag)
        if name in _MATH_TAGS:
            flush_text()
            blocks.append(_formula_block(child, page_number, start_index + len(blocks)))
            continue
        if name == "drawing":
            flush_text()
            alt = _drawing_alt_text(child)
            index = start_index + len(blocks)
            if not alt:
                logger.warning("DOCX image has no alt text index=%s", index)
            blocks.append(
                _make_block(
                    index=index,
                    page_number=page_number,
                    kind=BlockType.IMAGE,
                    text=alt,
                    candidate=Candidate(
                        source="docx",
                        value=alt or _IMAGE_PLACEHOLDER,
                    ),
                )
            )
            continue
        if name == "t":
            text_parts.append("".join(child.itertext()))
            continue
        _walk_inline(child, text_parts, flush_text, blocks, page_number, start_index)


def _formula_block(node: ET.Element, page_number: int, index: int) -> ExtractedBlock:
    math_el = (
        node if _local(node.tag) == "oMath" else _find_child(node, "oMath") or node
    )
    latex = omml_to_latex(math_el)
    candidate = None
    if latex:
        candidate = Candidate(source=CandidateSource.OMML, value=latex)
    else:
        logger.warning("OMML formula could not be converted to LaTeX index=%s", index)
    return _make_block(
        index=index,
        page_number=page_number,
        kind=BlockType.FORMULA,
        text=latex,
        candidate=candidate,
    )


def _blocks_from_table(
    table: ET.Element,
    page_number: int,
    start_index: int,
) -> list[ExtractedBlock]:
    extra: list[ExtractedBlock] = []
    cell_texts = _word_texts(table)
    extra.extend(_embedded_media_and_math(table, page_number))

    table_text = " ".join(cell_texts) or None
    ordered = [
        _make_block(
            index=start_index,
            page_number=page_number,
            kind=BlockType.TABLE,
            text=table_text,
            candidate=Candidate(
                source="docx",
                value=table_text or _TABLE_PLACEHOLDER,
            ),
        ),
        *extra,
    ]
    return [
        block.model_copy(update={"source_id": f"docx-{start_index + offset}"})
        for offset, block in enumerate(ordered)
    ]


def _embedded_media_and_math(
    root: ET.Element,
    page_number: int,
) -> list[ExtractedBlock]:
    blocks: list[ExtractedBlock] = []
    for child in _math_roots(root):
        blocks.append(_formula_block(child, page_number, len(blocks)))
    for drawing in (el for el in root.iter() if _local(el.tag) == "drawing"):
        alt = _drawing_alt_text(drawing)
        index = len(blocks)
        if not alt:
            logger.warning("DOCX image has no alt text index=%s", index)
        blocks.append(
            _make_block(
                index=index,
                page_number=page_number,
                kind=BlockType.IMAGE,
                text=alt,
                candidate=Candidate(source="docx", value=alt or _IMAGE_PLACEHOLDER),
            )
        )
    return blocks


def _math_roots(root: ET.Element) -> list[ET.Element]:
    found: list[ET.Element] = []
    for el in root.iter():
        if _local(el.tag) not in _MATH_TAGS:
            continue
        if any(_is_under(el, other) for other in found):
            continue
        found.append(el)
    return found


def _is_under(node: ET.Element, ancestor: ET.Element) -> bool:
    if node is ancestor:
        return False
    return any(child is node for child in ancestor.iter())


def _word_texts(root: ET.Element) -> list[str]:
    math_roots = _math_roots(root)
    texts: list[str] = []
    for el in root.iter():
        if _local(el.tag) != "t":
            continue
        if any(el is math or _is_under(el, math) for math in math_roots):
            continue
        value = "".join(el.itertext()).strip()
        if value:
            texts.append(value)
    return texts


def _drawing_alt_text(drawing: ET.Element) -> str | None:
    for el in drawing.iter():
        for key, value in el.attrib.items():
            if _local(key) not in {"descr", "name"}:
                continue
            stripped = value.strip()
            if stripped and stripped.lower() not in {"picture", "image"}:
                return stripped
    return None


def _make_block(
    *,
    index: int,
    page_number: int,
    kind: BlockType,
    text: str | None,
    candidate: Candidate | None,
) -> ExtractedBlock:
    return ExtractedBlock(
        source_id=f"docx-{index}",
        page_number=page_number,
        kind=kind,
        bbox=None,
        text=text,
        candidate=candidate,
        metadata={"origin": "docx"},
    )
