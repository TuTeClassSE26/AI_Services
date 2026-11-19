"""Edit one exam-import question with optional S3 images and a vision LLM."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import zipfile
from html import unescape
from pathlib import Path
from typing import Protocol, TypeVar
from uuid import UUID
from xml.etree import ElementTree

import pymupdf
from pydantic import BaseModel

from app.clients.openai_client import build_multimodal_user_content
from app.schemas.question_edits import (
    MAX_QUESTION_EDIT_DOCX_CHARS,
    MAX_QUESTION_EDIT_IMAGES,
    MAX_QUESTION_EDIT_PDF_PAGES,
    QuestionEditProposal,
    QuestionEditRequested,
)
from app.services.exam_import.preview_generator import _PYMUPDF_EXECUTOR

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_SYSTEM_PROMPT = """\
Bạn là trợ lý chỉnh một câu hỏi đề thi. Chỉ sửa đúng câu được gửi.

Quy tắc:
- Giữ markdown, công thức `$...$` (không thêm khoảng trắng trong delimiter), bảng `tabular`, và ảnh `![]()`.
- Giữ liên kết tài liệu `[tiêu đề](file.pdf|docx)` khi giáo viên không yêu cầu xóa.
- Không bịa URL ảnh mới. Không xóa `tabular` / `![]()` trừ khi giáo viên yêu cầu rõ.
- Không đổi điểm số. Không xuất trường score.
- questionType chỉ là MCQ hoặc ESSAY.
- MCQ: ít nhất 2 phương án, ít nhất 1 isCorrect. ESSAY: choices rỗng.
- orderIndex của phương án bắt đầu từ 1 (A=1, B=2, …), không dùng 0.
- Khi đổi sang MCQ: tách A/B/C/D sang choices. content (đề) không còn liệt kê A B C D. Mỗi choice.content chỉ là nội dung phương án, công thức bọc `$...$`.
- Nếu không chắc đáp án đúng, giữ isCorrect cũ và ghi warning ngắn.
- Chỉ làm đúng yêu cầu trong prompt của giáo viên.
- Ảnh, trang PDF render, và đoạn trích DOCX đính kèm (nếu có) là ngữ cảnh của câu này.
"""

_PAGE_MATRIX = pymupdf.Matrix(1.5, 1.5)
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class ImageObjectStore(Protocol):
    """Download object bytes by key, or None when the object is missing."""

    async def get_object_if_exists(self, s3_key: str) -> bytes | None:
        """Return object bytes, or None when the key does not exist."""
        ...


class StructuredLlmClient(Protocol):
    """Subset of OpenAIClient used for structured vision completions."""

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[T],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> T:
        """Create a structured completion validated against ``response_model``."""
        ...


class QuestionEditor:
    """Load question images from object storage and propose a PATCH-shaped edit."""

    def __init__(
        self,
        storage: ImageObjectStore,
        llm: StructuredLlmClient,
        *,
        max_images: int = MAX_QUESTION_EDIT_IMAGES,
    ) -> None:
        self._storage = storage
        self._llm = llm
        self._max_images = max_images

    async def edit(self, command: QuestionEditRequested) -> QuestionEditProposal:
        """Download up to ``max_images`` and return a structured proposal.

        Missing S3 objects are skipped. If every image is missing the call
        continues as text-only. PDF attachments are rendered as page images;
        DOCX attachments contribute extracted text in the prompt.
        """
        images, document_notes = await self._load_attachments(command)
        user_text = _build_user_prompt(command, document_notes)
        messages: list[dict[str, object]] = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": build_multimodal_user_content(user_text, images),
            },
        ]
        logger.info(
            "Question edit calling vision model edit_id=%s job_id=%s image_count=%s notes=%s",
            command.edit_id,
            command.job_id,
            len(images),
            len(document_notes),
        )
        return await self._llm.create_structured_completion(
            messages,
            QuestionEditProposal,
        )

    async def _load_attachments(
        self,
        command: QuestionEditRequested,
    ) -> tuple[list[tuple[str, bytes]], list[str]]:
        loaded: list[tuple[str, bytes]] = []
        notes: list[str] = []
        loaded_names: set[str] = set()
        for key in command.image_keys:
            name = Path(key).name.casefold()
            if name in loaded_names:
                continue
            payload = await self._storage.get_object_if_exists(key)
            if not payload:
                logger.info(
                    "Question edit skipped missing attachment edit_id=%s key=%s",
                    command.edit_id,
                    key,
                )
                continue
            suffix = Path(key).suffix.lower()
            if suffix == ".pdf":
                remaining = self._max_images - len(loaded)
                if remaining <= 0:
                    break
                pages = await self._render_pdf_pages(
                    payload,
                    min(MAX_QUESTION_EDIT_PDF_PAGES, remaining),
                    command.edit_id,
                )
                if pages:
                    loaded.extend(("image/png", page) for page in pages)
                    loaded_names.add(name)
                continue
            if suffix == ".docx":
                text = _extract_docx_text(payload)
                if text:
                    notes.append(f"Nội dung tệp {Path(key).name}:\n{text}")
                loaded_names.add(name)
                continue
            if len(loaded) >= self._max_images:
                break
            loaded.append((_mime_from_key(key), payload))
            loaded_names.add(name)

        if (
            len(loaded) < self._max_images
            and command.preview_key
            and command.page_number
            and command.page_number > 0
        ):
            page_png = await self._render_preview_page(
                command.preview_key,
                command.page_number,
                command.edit_id,
            )
            if page_png:
                loaded.append(("image/png", page_png))
        return loaded, notes

    async def _render_preview_page(
        self,
        preview_key: str,
        page_number: int,
        edit_id: UUID,
    ) -> bytes | None:
        pdf_bytes = await self._storage.get_object_if_exists(preview_key)
        if not pdf_bytes:
            logger.info(
                "Question edit skipped missing preview edit_id=%s key=%s",
                edit_id,
                preview_key,
            )
            return None
        pages = await self._render_pdf_pages(
            pdf_bytes, 1, edit_id, start_page=page_number
        )
        return pages[0] if pages else None

    async def _render_pdf_pages(
        self,
        pdf_bytes: bytes,
        page_count: int,
        edit_id: UUID,
        *,
        start_page: int = 1,
    ) -> list[bytes]:
        loop = asyncio.get_running_loop()
        rendered = await loop.run_in_executor(
            _PYMUPDF_EXECUTOR,
            _render_pdf_pages_png,
            pdf_bytes,
            start_page,
            page_count,
            str(edit_id),
        )
        return rendered or []


def _mime_from_key(s3_key: str) -> str:
    suffix = Path(s3_key).suffix.lower()
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(suffix, "image/png")


def _render_pdf_page_png(
    pdf_bytes: bytes, page_number: int, source_id: str
) -> bytes | None:
    """Render one 1-based PDF page to PNG. Must run on ``_PYMUPDF_EXECUTOR``."""
    pages = _render_pdf_pages_png(pdf_bytes, page_number, 1, source_id)
    return pages[0] if pages else None


def _render_pdf_pages_png(
    pdf_bytes: bytes,
    start_page: int,
    page_count: int,
    source_id: str,
) -> list[bytes]:
    """Render consecutive 1-based PDF pages to PNG. Must run on ``_PYMUPDF_EXECUTOR``."""
    index = start_page - 1
    if index < 0 or page_count <= 0 or not pdf_bytes:
        return []
    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as error:  # noqa: BLE001 — keep edit path resilient
        logger.warning(
            "Question edit PDF open failed source_id=%s error_type=%s",
            source_id,
            type(error).__name__,
        )
        return []
    try:
        rendered: list[bytes] = []
        last = min(document.page_count, index + page_count)
        for page_index in range(index, last):
            pixmap = document[page_index].get_pixmap(matrix=_PAGE_MATRIX, alpha=False)
            rendered.append(pixmap.tobytes("png"))
        return rendered
    except Exception as error:  # noqa: BLE001 — keep edit path resilient
        logger.warning(
            "Question edit PDF page render failed source_id=%s error_type=%s",
            source_id,
            type(error).__name__,
        )
        return []
    finally:
        document.close()


def _extract_docx_text(docx_bytes: bytes) -> str:
    if not docx_bytes:
        return ""
    try:
        with zipfile.ZipFile(io.BytesIO(docx_bytes)) as archive:
            xml = archive.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile, OSError):
        return ""
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        text = re.sub(rb"</w:p>", b"\n", xml)
        text = re.sub(rb"<[^>]+>", b"", text)
        return unescape(text.decode("utf-8", errors="ignore")).strip()[
            :MAX_QUESTION_EDIT_DOCX_CHARS
        ]
    parts: list[str] = []
    for node in root.iter(f"{_W_NS}t"):
        if node.text:
            parts.append(node.text)
        if node.tail:
            parts.append(node.tail)
    collapsed = re.sub(
        r"[ \t]+", " ", "\n".join(part.strip() for part in parts if part.strip())
    )
    return collapsed.strip()[:MAX_QUESTION_EDIT_DOCX_CHARS]


def _build_user_prompt(
    command: QuestionEditRequested, document_notes: list[str] | None = None
) -> str:
    snapshot = command.snapshot.model_dump(mode="json", by_alias=True)
    notes = "\n\n".join(note.strip() for note in (document_notes or []) if note.strip())
    extra = f"\n\nTài liệu đính kèm (trích văn bản):\n{notes}" if notes else ""
    return (
        f"Yêu cầu của giáo viên:\n{command.prompt.strip()}\n\n"
        "Câu hỏi hiện tại (JSON):\n"
        f"{json.dumps(snapshot, ensure_ascii=False, indent=2)}\n\n"
        "Trả về JSON câu đề xuất. Ảnh đính kèm (nếu có) là hình của câu này."
        f"{extra}"
    )
