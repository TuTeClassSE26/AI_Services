"""Unit tests for question-edit vision pipeline without calling OpenAI."""

from __future__ import annotations

import io
import zipfile
from uuid import uuid4

import pymupdf
import pytest
from app.schemas.question_edits import (
    QuestionEditChoiceProposal,
    QuestionEditProposal,
    QuestionEditRequested,
    QuestionEditSnapshot,
)
from app.services.exam_import.question_editor import QuestionEditor


class _FakeStore:
    def __init__(self, objects: dict[str, bytes]) -> None:
        self.objects = objects

    async def get_object_if_exists(self, s3_key: str) -> bytes | None:
        return self.objects.get(s3_key)


class _FakeLlm:
    def __init__(self, proposal: QuestionEditProposal) -> None:
        self.proposal = proposal
        self.messages: list[dict[str, object]] | None = None

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[QuestionEditProposal],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> QuestionEditProposal:
        self.messages = messages
        return self.proposal


def _proposal() -> QuestionEditProposal:
    return QuestionEditProposal(
        content="Đề mới",
        question_type="MCQ",
        explanation="Vì A",
        warning=None,
        choices=[
            QuestionEditChoiceProposal(
                label="A", content="1", is_correct=True, order_index=1
            ),
            QuestionEditChoiceProposal(
                label="B", content="2", is_correct=False, order_index=2
            ),
        ],
    )


def _command(**overrides: object) -> QuestionEditRequested:
    values: dict[str, object] = {
        "edit_id": uuid4(),
        "question_id": uuid4(),
        "prompt": "Rút gọn đề",
        "snapshot": QuestionEditSnapshot(
            content="Đề cũ",
            question_type="MCQ",
            choices=[],
        ),
        "image_keys": ["imports/job/figures/fig.png"],
        "preview_key": None,
        "page_number": None,
        "bucket": "bucket",
    }
    values.update(overrides)
    return QuestionEditRequested.model_validate(values)


@pytest.mark.asyncio
async def test_question_editor_sends_downloaded_images_to_llm() -> None:
    llm = _FakeLlm(_proposal())
    editor = QuestionEditor(
        _FakeStore({"imports/job/figures/fig.png": b"png-bytes"}), llm
    )

    result = await editor.edit(_command())

    assert result.content == "Đề mới"
    assert llm.messages is not None
    user_content = llm.messages[1]["content"]
    assert isinstance(user_content, list)
    assert user_content[0]["type"] == "text"
    assert user_content[1]["type"] == "image_url"
    assert str(user_content[1]["image_url"]["url"]).startswith("data:image/png;base64,")


@pytest.mark.asyncio
async def test_question_editor_skips_crop_when_figure_already_loaded() -> None:
    llm = _FakeLlm(_proposal())
    editor = QuestionEditor(
        _FakeStore(
            {
                "imports/job/figures/fig.png": b"figure-bytes",
                "imports/job/crops/fig.png": b"crop-bytes",
            }
        ),
        llm,
    )

    await editor.edit(
        _command(
            image_keys=[
                "imports/job/figures/fig.png",
                "imports/job/crops/fig.png",
            ]
        )
    )

    user_content = llm.messages[1]["content"]  # type: ignore[index]
    assert isinstance(user_content, list)
    assert len(user_content) == 2
    assert user_content[1]["type"] == "image_url"


@pytest.mark.asyncio
async def test_question_editor_falls_back_to_crop_when_figure_missing() -> None:
    llm = _FakeLlm(_proposal())
    editor = QuestionEditor(
        _FakeStore({"imports/job/crops/fig.png": b"crop-bytes"}),
        llm,
    )

    await editor.edit(
        _command(
            image_keys=[
                "imports/job/figures/fig.png",
                "imports/job/crops/fig.png",
            ]
        )
    )

    user_content = llm.messages[1]["content"]  # type: ignore[index]
    assert isinstance(user_content, list)
    assert len(user_content) == 2


@pytest.mark.asyncio
async def test_question_editor_missing_images_still_runs_text_only() -> None:
    llm = _FakeLlm(_proposal())
    editor = QuestionEditor(_FakeStore({}), llm)

    result = await editor.edit(_command(image_keys=["imports/job/figures/missing.png"]))

    assert result.question_type == "MCQ"
    user_content = llm.messages[1]["content"]  # type: ignore[index]
    assert isinstance(user_content, list)
    assert len(user_content) == 1
    assert user_content[0]["type"] == "text"


@pytest.mark.asyncio
async def test_question_editor_renders_preview_page_when_under_image_cap() -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "page-one")
    pdf_bytes = document.tobytes()
    document.close()
    llm = _FakeLlm(_proposal())
    editor = QuestionEditor(
        _FakeStore({"imports/job/preview.pdf": pdf_bytes}),
        llm,
    )

    await editor.edit(
        _command(
            image_keys=[],
            preview_key="imports/job/preview.pdf",
            page_number=1,
        )
    )

    user_content = llm.messages[1]["content"]  # type: ignore[index]
    assert isinstance(user_content, list)
    assert len(user_content) == 2
    assert str(user_content[1]["image_url"]["url"]).startswith("data:image/png;base64,")


def _docx_bytes(text: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>",
        )
        archive.writestr("[Content_Types].xml", "<Types></Types>")
    return buffer.getvalue()


@pytest.mark.asyncio
async def test_question_editor_renders_attached_pdf_pages() -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "attached-pdf")
    pdf_bytes = document.tobytes()
    document.close()
    llm = _FakeLlm(_proposal())
    editor = QuestionEditor(
        _FakeStore({"imports/job/figures/notes.pdf": pdf_bytes}),
        llm,
    )

    await editor.edit(_command(image_keys=["imports/job/figures/notes.pdf"]))

    user_content = llm.messages[1]["content"]  # type: ignore[index]
    assert isinstance(user_content, list)
    assert len(user_content) == 2
    assert str(user_content[1]["image_url"]["url"]).startswith("data:image/png;base64,")
    assert "Tài liệu đính kèm" not in user_content[0]["text"]


@pytest.mark.asyncio
async def test_question_editor_appends_docx_text_to_prompt() -> None:
    llm = _FakeLlm(_proposal())
    editor = QuestionEditor(
        _FakeStore(
            {"imports/job/figures/guide.docx": _docx_bytes("Công thức mẫu Pythagoras")}
        ),
        llm,
    )

    await editor.edit(_command(image_keys=["imports/job/figures/guide.docx"]))

    user_content = llm.messages[1]["content"]  # type: ignore[index]
    assert isinstance(user_content, list)
    assert len(user_content) == 1
    assert "Công thức mẫu Pythagoras" in user_content[0]["text"]
    assert "guide.docx" in user_content[0]["text"]
