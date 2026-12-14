"""Unit tests for question-edit vision pipeline without calling OpenAI."""

from __future__ import annotations

import io
import zipfile
from uuid import uuid4

import pymupdf
import pytest
from app.core.exceptions import ExternalServiceError, JobValidationError
from app.schemas.question_edits import (
    QuestionEditChoiceProposal,
    QuestionEditChoiceSnapshot,
    QuestionEditProposal,
    QuestionEditRequested,
    QuestionEditSnapshot,
)
from app.services.exam_import.question_editor import (
    FIGURE_SOURCE_ATTEMPTS,
    QuestionEditor,
)
from pydantic import BaseModel, ValidationError


class _FakeStore:
    def __init__(self, objects: dict[str, bytes]) -> None:
        self.objects = objects

    async def get_object_if_exists(self, s3_key: str) -> bytes | None:
        return self.objects.get(s3_key)

    async def put_bytes(self, s3_key: str, content: bytes, content_type: str) -> None:
        self.objects[s3_key] = content


class _FakeLlm:
    def __init__(
        self, proposal: QuestionEditProposal, explanation: str | None = "Lời giải mới"
    ) -> None:
        self.proposal = proposal
        self.explanation = explanation
        self.messages: list[dict[str, object]] | None = None
        # The follow-up call that rewrites a stale solution, when one is made.
        self.explanation_messages: list[dict[str, object]] | None = None
        # Verdicts the solve step of an edited MCQ/true-false item returns (default: the proposal's).
        self.key: dict[str, bool] | None = None
        self.rekey_messages: list[dict[str, object]] | None = None

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[BaseModel],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> BaseModel:
        if response_model is QuestionEditProposal:
            self.messages = messages
            return self.proposal
        self.explanation_messages = messages
        if self.explanation is None:
            raise ExternalServiceError("model unavailable")
        if "choices" in response_model.model_fields:
            # The solve step of an edited MCQ/true-false item: by default it agrees with the key.
            self.rekey_messages = messages
            key = self.key or {
                (choice.label or chr(ord("A") + index)): choice.is_correct
                for index, choice in enumerate(self.proposal.choices)
            }
            return response_model.model_validate(
                {
                    "explanation": self.explanation,
                    "choices": [
                        {"label": label, "is_correct": verdict}
                        for label, verdict in key.items()
                    ],
                }
            )
        try:
            return response_model.model_validate({"explanation": self.explanation})
        except ValidationError as error:
            # The real client reports a reply that does not fit the schema as a typed error.
            raise JobValidationError(
                "structured output does not match the schema"
            ) from error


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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prompt", "content", "llm_flag", "expected"),
    [
        ("Thêm hình minh họa cho câu này", "Đề mới", False, True),
        ("Vẽ hình giúp mình", "Đề mới", False, True),
        ("Sửa lỗi chính tả", "Đề mới", False, False),
        ("Thêm hình chóp S.ABCD vào đề", "Đề mới", False, False),
        ("Rút gọn đề", "Đề mới", True, True),
        ("Đổi đề", "Quan sát hình vẽ bên, tính độ dài AB.", False, True),
    ],
)
async def test_question_editor_flags_edits_that_need_a_figure(
    prompt: str, content: str, llm_flag: bool, expected: bool
) -> None:
    proposal = _proposal().model_copy(
        update={"content": content, "needs_visual": llm_flag}
    )
    editor = QuestionEditor(_FakeStore({}), _FakeLlm(proposal))

    result = await editor.edit(_command(prompt=prompt, image_keys=[]))

    assert result.needs_visual is expected
    assert result.model_dump(by_alias=True)["needsVisual"] is expected


def test_question_edit_proposal_defaults_to_no_figure() -> None:
    assert _proposal().needs_visual is False


_OLD_FIGURE = (
    "Cho đường tròn (O; 5 cm). Lấy điểm A nằm ngoài (O) sao cho OA = 13 cm. "
    "Kẻ các tiếp tuyến AB, AC với (O) (B, C là các tiếp điểm)."
)
_NEW_FIGURE = (
    "Cho đường tròn (O; 6 cm). Lấy điểm A nằm ngoài (O) sao cho OA = 10 cm. "
    "Kẻ các tiếp tuyến AB, AC với (O) (B, C là các tiếp điểm)."
)


def _figure_command(prompt: str) -> QuestionEditRequested:
    return _command(
        prompt=prompt,
        image_keys=[],
        snapshot=QuestionEditSnapshot(
            content="Cho hình vẽ bên (độ dài tính theo cm). Tính AB.",
            question_type="MCQ",
            choices=[],
            figure_source=_OLD_FIGURE,
            visual_role="data",
            has_figure=True,
        ),
    )


@pytest.mark.asyncio
async def test_edit_of_a_figure_question_returns_the_redrawn_figure_data() -> None:
    proposal = _proposal().model_copy(update={"figure_source": _NEW_FIGURE})
    llm = _FakeLlm(proposal)
    result = await QuestionEditor(_FakeStore({}), llm).edit(
        _figure_command("Đổi bán kính thành 6 cm, OA = 10 cm")
    )

    assert result.needs_visual is True
    assert result.figure_source == _NEW_FIGURE
    assert result.model_dump(by_alias=True)["figureSource"] == _NEW_FIGURE
    prompt = str(llm.messages[-1]["content"])  # type: ignore[index]
    assert _OLD_FIGURE in prompt and "Học sinh KHÔNG thấy" in prompt


@pytest.mark.asyncio
async def test_undrawable_figure_data_falls_back_to_the_stem_with_a_warning() -> None:
    proposal = _proposal().model_copy(
        update={"figure_source": "Một hình gì đó rất đẹp"}
    )
    result = await QuestionEditor(_FakeStore({}), _FakeLlm(proposal)).edit(
        _figure_command("Đổi số liệu")
    )

    assert result.needs_visual is True
    assert result.figure_source is None
    assert result.warning and "dữ kiện hình" in result.warning


@pytest.mark.asyncio
async def test_teacher_can_remove_the_figure_with_an_ai_edit() -> None:
    proposal = _proposal().model_copy(update={"figure_source": _NEW_FIGURE})
    result = await QuestionEditor(_FakeStore({}), _FakeLlm(proposal)).edit(
        _figure_command("Bỏ hình, viết đủ dữ kiện bằng lời")
    )

    assert result.needs_visual is False
    assert result.figure_source is None


@pytest.mark.asyncio
async def test_a_changed_figure_is_redrawn_and_a_removed_one_is_written_into_the_stem() -> (
    None
):
    redraw = await QuestionEditor(
        _FakeStore({}),
        _FakeLlm(_proposal().model_copy(update={"figure_source": _NEW_FIGURE})),
    ).edit(_figure_command("Đổi bán kính thành 6 cm, OA = 10 cm"))
    assert redraw.figure_action == "redraw"

    removed = await QuestionEditor(
        _FakeStore({}),
        _FakeLlm(
            _proposal().model_copy(update={"content": "Cho hình vẽ bên. Tính AB."})
        ),
    ).edit(_figure_command("Bỏ hình"))
    assert removed.figure_action == "remove"
    # The student no longer sees the figure: its data is now in the stem.
    assert "OA = 13 cm" in removed.content and "hình vẽ bên" not in removed.content


@pytest.mark.asyncio
async def test_a_wording_edit_keeps_the_current_figure() -> None:
    proposal = _proposal().model_copy(
        update={
            "content": "Cho hình vẽ bên (độ dài tính theo cm). Hãy tính độ dài đoạn AB.",
            "figure_source": _OLD_FIGURE,
        }
    )
    result = await QuestionEditor(_FakeStore({}), _FakeLlm(proposal)).edit(
        _figure_command("Viết lại câu hỏi cho rõ")
    )
    assert result.needs_visual is True
    assert result.figure_action == "keep"


@pytest.mark.asyncio
async def test_a_point_the_figure_lacks_is_flagged_when_the_figure_data_was_not_updated() -> (
    None
):
    proposal = _proposal().model_copy(
        update={
            "content": "Cho hình vẽ bên. Tính độ dài AK.",
            "figure_source": _OLD_FIGURE,
        }
    )
    result = await QuestionEditor(_FakeStore({}), _FakeLlm(proposal)).edit(
        _figure_command("Hỏi độ dài AK")
    )
    assert result.figure_action == "keep"
    assert result.warning and "điểm K" in result.warning


def _text_command(prompt: str) -> QuestionEditRequested:
    return _command(
        prompt=prompt,
        image_keys=[],
        snapshot=QuestionEditSnapshot(
            content="Đề cũ", question_type="ESSAY", choices=[]
        ),
    )


class _FigureRewriteLlm(_FakeLlm):
    """Returns a drawable construction when asked to rewrite the figure source."""

    def __init__(self, proposal: QuestionEditProposal, rewritten: str) -> None:
        super().__init__(proposal)
        self.rewritten = rewritten
        self.rewrites = 0

    async def create_structured_completion(self, messages, response_model, model=None, temperature=0.0):  # type: ignore[no-untyped-def]
        if (
            "figure_source" in response_model.model_fields
            and response_model is not QuestionEditProposal
        ):
            self.rewrites += 1
            return response_model.model_validate({"figure_source": self.rewritten})
        return await super().create_structured_completion(
            messages, response_model, model, temperature
        )


_ESSAY_WITH_FIGURE = QuestionEditProposal(
    content=(
        "Cho đường tròn (O; 6 cm). Lấy điểm A nằm ngoài (O) sao cho OA = 10 cm. Kẻ các tiếp "
        "tuyến AB, AC với (O) (B, C là các tiếp điểm). Tính độ dài AB."
    ),
    question_type="ESSAY",
    explanation="AB = 8 cm",
    needs_visual=True,
)


@pytest.mark.asyncio
async def test_asking_for_a_figure_draws_it_and_stores_a_preview() -> None:
    store = _FakeStore({})
    proposal = _ESSAY_WITH_FIGURE.model_copy(update={"figure_source": _NEW_FIGURE})
    result = await QuestionEditor(store, _FakeLlm(proposal, "AB = 8 cm")).edit(
        _text_command("Thêm hình minh họa")
    )
    assert result.figure_action == "redraw"
    assert result.figure_preview_key and result.figure_preview_key.endswith(
        "figure.svg"
    )
    assert store.objects[result.figure_preview_key].lstrip().startswith(b"<")


@pytest.mark.asyncio
async def test_an_undrawable_figure_source_is_rewritten_until_it_draws() -> None:
    llm = _FigureRewriteLlm(
        _ESSAY_WITH_FIGURE.model_copy(
            update={"figure_source": "Một hình gì đó rất đẹp"}
        ),
        _NEW_FIGURE,
    )
    result = await QuestionEditor(_FakeStore({}), llm).edit(_text_command("Thêm hình"))
    assert llm.rewrites == 1
    assert result.figure_source == _NEW_FIGURE
    assert result.figure_action == "redraw" and result.figure_preview_key


@pytest.mark.asyncio
async def test_a_figure_request_settles_a_drawable_construction_before_the_stem() -> (
    None
):
    llm = _FigureRewriteLlm(
        _ESSAY_WITH_FIGURE.model_copy(
            update={"figure_source": "Một hình không vẽ được"}
        ),
        _NEW_FIGURE,
    )
    command = _command(
        prompt="Đổi thành bài hình học kèm hình vẽ",
        image_keys=[],
        snapshot=QuestionEditSnapshot(
            content="Cho đường tròn (O; 6 cm) và OA = 10 cm. Tính AB.",
            question_type="ESSAY",
            choices=[],
        ),
    )
    result = await QuestionEditor(_FakeStore({}), llm).edit(command)
    # One call settles the figure; the stem is then written around it, with no repair round.
    assert llm.rewrites == 1
    assert result.figure_source == _NEW_FIGURE
    assert result.figure_action == "redraw" and result.figure_preview_key
    assert any("ĐÃ CHỐT" in str(message) for message in llm.messages)


@pytest.mark.asyncio
async def test_no_figure_is_promised_when_none_can_be_drawn() -> None:
    llm = _FigureRewriteLlm(
        _ESSAY_WITH_FIGURE.model_copy(
            update={
                "content": "Quan sát hình bên và tính giá trị của x.",
                "figure_source": None,
            }
        ),
        "Vẫn không vẽ được",
    )
    result = await QuestionEditor(_FakeStore({}), llm).edit(_text_command("Thêm hình"))
    assert llm.rewrites == FIGURE_SOURCE_ATTEMPTS - 1
    assert result.figure_action == "none" and result.figure_preview_key is None
    assert result.warning and "Chưa dựng được hình" in result.warning


def _tangent_mcq(
    keyed: str, others: tuple[str, ...], figure_source: str | None
) -> QuestionEditProposal:
    contents = (keyed, *others)
    return QuestionEditProposal(
        content="Cho hình vẽ bên (độ dài tính theo cm). Tính độ dài AB.",
        question_type="MCQ",
        figure_source=figure_source,
        choices=[
            QuestionEditChoiceProposal(
                label=chr(ord("A") + index),
                content=content,
                is_correct=index == 0,
                order_index=index + 1,
            )
            for index, content in enumerate(contents)
        ],
    )


@pytest.mark.asyncio
async def test_a_key_that_disagrees_with_the_redrawn_figure_is_flagged() -> None:
    # (O; 6), OA = 10: the tangent AB is 8, choice C, not the keyed 6.
    proposal = _tangent_mcq("6 cm", ("7 cm", "8 cm", "10 cm"), _NEW_FIGURE)
    result = await QuestionEditor(_FakeStore({}), _FakeLlm(proposal)).edit(
        _figure_command("Đổi bán kính thành 6 cm, OA = 10 cm")
    )

    assert (
        result.warning
        == "Đáp án A không khớp với hình: theo dữ kiện, AB = 8. Phương án C mới đúng."
    )
    # The key stays as proposed: the teacher decides.
    assert [choice.is_correct for choice in result.choices] == [
        True,
        False,
        False,
        False,
    ]


@pytest.mark.asyncio
async def test_a_key_that_matches_the_figure_is_not_flagged() -> None:
    proposal = _tangent_mcq("8 cm", ("6 cm", "7 cm", "10 cm"), _NEW_FIGURE)
    result = await QuestionEditor(_FakeStore({}), _FakeLlm(proposal)).edit(
        _figure_command("Đổi bán kính thành 6 cm, OA = 10 cm")
    )

    assert result.warning is None


@pytest.mark.asyncio
async def test_the_key_is_checked_against_the_kept_figure_when_the_ai_did_not_redraw_it() -> (
    None
):
    # The current figure (O; 5), OA = 13 stays: AB is 12, which no choice gives.
    proposal = _tangent_mcq("10 cm", ("9 cm", "11 cm", "13 cm"), None)
    result = await QuestionEditor(_FakeStore({}), _FakeLlm(proposal)).edit(
        _figure_command("Viết lại đề cho gọn")
    )

    assert result.warning == (
        "Đáp án A không khớp với hình: theo dữ kiện, AB = 12. Không phương án nào đúng; hãy sửa lại các phương án."
    )


_OLD_SOLUTION = "Từ hình vẽ, AK là đường kính của (O) nên K thuộc (O). Chọn A."


def _right_triangle_command(
    prompt: str, explanation: str = _OLD_SOLUTION
) -> QuestionEditRequested:
    return _command(
        prompt=prompt,
        image_keys=[],
        snapshot=QuestionEditSnapshot(
            content="Tam giác ABC vuông tại A có AB = 6 cm, AC = 8 cm, kẻ đường cao AH. Tính AH.",
            question_type="MCQ",
            explanation=explanation,
            choices=[
                QuestionEditChoiceSnapshot(
                    label="A", content="4,8 cm", is_correct=True
                ),
                QuestionEditChoiceSnapshot(label="B", content="5 cm"),
            ],
        ),
    )


def _right_triangle_proposal(
    ab: str, ac: str, keyed: str, explanation: str | None
) -> QuestionEditProposal:
    return QuestionEditProposal(
        content=f"Tam giác ABC vuông tại A có AB = {ab} cm, AC = {ac} cm, kẻ đường cao AH. Tính AH.",
        question_type="MCQ",
        explanation=explanation,
        choices=[
            QuestionEditChoiceProposal(
                label="A", content=keyed, is_correct=True, order_index=1
            ),
            QuestionEditChoiceProposal(label="B", content="5 cm", order_index=2),
        ],
    )


@pytest.mark.asyncio
async def test_a_solution_copied_from_before_the_edit_is_rewritten() -> None:
    old = "Áp dụng hệ thức $AH = AB.AC/BC = 6.8/10 = 4,8$. Chọn A."
    llm = _FakeLlm(
        _right_triangle_proposal("9", "12", "7,2 cm", old),
        "AH = 9.12/15 = 7,2. Chọn A.",
    )
    result = await QuestionEditor(_FakeStore({}), llm).edit(
        _right_triangle_command("Đổi AB = 9, AC = 12", explanation=old)
    )

    assert result.explanation == "AH = 9.12/15 = 7,2. Chọn A."
    assert result.warning is None
    # An edited MCQ is solved again from the new question (key and solution together).
    sent = str(llm.rekey_messages)
    assert "AB = 9 cm" in sent and "A. 7,2 cm" in sent


@pytest.mark.asyncio
async def test_a_missing_solution_of_a_changed_question_is_written() -> None:
    llm = _FakeLlm(_right_triangle_proposal("9", "12", "7,2 cm", None))
    result = await QuestionEditor(_FakeStore({}), llm).edit(
        _right_triangle_command("Đổi số liệu")
    )

    assert result.explanation == "Lời giải mới"


@pytest.mark.asyncio
async def test_a_solution_about_points_the_question_no_longer_has_is_rewritten() -> (
    None
):
    # Only the wording changes, but the solution still speaks of the old figure (AK, K).
    llm = _FakeLlm(_right_triangle_proposal("6", "8", "4,8 cm", _OLD_SOLUTION))
    result = await QuestionEditor(_FakeStore({}), llm).edit(
        _right_triangle_command("Viết gọn lại")
    )

    assert result.explanation == "Lời giải mới"


@pytest.mark.asyncio
async def test_a_solution_that_still_fits_is_kept_without_a_second_call() -> None:
    fits = "Áp dụng hệ thức lượng: $AH = AB.AC/BC = 4,8$. Chọn A."
    llm = _FakeLlm(_right_triangle_proposal("6", "8", "4,8 cm", fits))
    result = await QuestionEditor(_FakeStore({}), llm).edit(
        _right_triangle_command("Viết gọn lại", explanation=fits)
    )

    assert result.explanation == fits
    assert llm.explanation_messages is None


@pytest.mark.asyncio
async def test_a_stale_solution_is_cleared_with_a_warning_when_it_cannot_be_rewritten() -> (
    None
):
    llm = _FakeLlm(
        _right_triangle_proposal("9", "12", "7,2 cm", None), explanation=None
    )
    result = await QuestionEditor(_FakeStore({}), llm).edit(
        _right_triangle_command("Đổi số liệu")
    )

    # Empty, not None: None would keep the old solution on the new question.
    assert result.explanation == ""
    assert result.warning and "hãy viết lại lời giải" in result.warning


def _true_false_proposal(question_type: str = "TRUE_FALSE") -> QuestionEditProposal:
    return QuestionEditProposal(
        content="Cho tam giác ABC vuông tại A có AB = 6 cm, AC = 8 cm.",
        question_type=question_type,
        explanation="BC = 10.",
        choices=(
            [
                QuestionEditChoiceProposal(
                    label="a", content="$BC = 10$ cm", is_correct=True
                ),
                QuestionEditChoiceProposal(
                    label="b", content="$\\sin B = 0,6$", is_correct=True
                ),
            ]
            if question_type != "ESSAY"
            else []
        ),
    )


def _true_false_command(prompt: str) -> QuestionEditRequested:
    return _command(
        prompt=prompt,
        image_keys=[],
        snapshot=QuestionEditSnapshot(
            content="Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm.",
            question_type="TRUE_FALSE",
            choices=[
                QuestionEditChoiceSnapshot(
                    label="a", content="$BC = 5$ cm", is_correct=True
                ),
                QuestionEditChoiceSnapshot(
                    label="b", content="$\\sin B = 0,8$", is_correct=True
                ),
            ],
        ),
    )


@pytest.mark.asyncio
async def test_a_true_false_question_stays_true_false_after_an_edit() -> None:
    llm = _FakeLlm(_true_false_proposal())
    result = await QuestionEditor(_FakeStore({}), llm).edit(
        _true_false_command("Đổi số liệu AB = 6, AC = 8")
    )

    assert result.question_type == "TRUE_FALSE"
    assert len(result.choices) == 2


@pytest.mark.asyncio
async def test_an_edit_that_turns_the_question_into_an_essay_unasked_is_retried() -> (
    None
):
    class _TwoAnswers(_FakeLlm):
        calls = 0

        async def create_structured_completion(self, messages, response_model, model=None, temperature=0.0):  # type: ignore[no-untyped-def]
            if response_model is QuestionEditProposal:
                self.calls += 1
                return (
                    _true_false_proposal("ESSAY") if self.calls == 1 else self.proposal
                )
            return await super().create_structured_completion(
                messages, response_model, model, temperature
            )

    llm = _TwoAnswers(_true_false_proposal())
    result = await QuestionEditor(_FakeStore({}), llm).edit(
        _true_false_command("Tăng độ khó bài hình, thêm đường cao")
    )

    assert llm.calls == 2
    assert result.question_type == "TRUE_FALSE"


@pytest.mark.asyncio
async def test_the_key_of_an_edited_true_false_item_is_solved_again() -> None:
    llm = _FakeLlm(_true_false_proposal())
    llm.key = {"a": True, "b": False}
    result = await QuestionEditor(_FakeStore({}), llm).edit(
        _true_false_command("Đổi số liệu AB = 6, AC = 8")
    )

    assert [choice.is_correct for choice in result.choices] == [True, False]
    assert result.warning is not None and "giải lại" in result.warning
    assert llm.rekey_messages is not None


def test_the_question_type_changes_only_when_the_teacher_asks() -> None:
    from app.services.exam_import.question_editor import requested_question_type

    assert requested_question_type("Tăng độ khó bài hình", "MCQ") == "MCQ"
    assert (
        requested_question_type("Đổi thành bài hình học kèm hình vẽ", "TRUE_FALSE")
        == "TRUE_FALSE"
    )
    assert requested_question_type("Đổi sang tự luận", "MCQ") == "ESSAY"
    assert requested_question_type("Chuyển thành câu đúng/sai", "MCQ") == "TRUE_FALSE"
    assert (
        requested_question_type("Đổi loại câu giữa trắc nghiệm và tự luận.", "ESSAY")
        == "MCQ"
    )


# --- Redrawing the figure a question shows ----------------------------------------------------

_PYRAMID_STEM = (
    "Quan sát hình vẽ bên của hình chóp $S.ABCD$. Hãy xác định giao điểm của đường thẳng $SO$ "
    "với mặt phẳng đi qua ba điểm $M, C, N$.\n\n![](imports/job/figures/fig.png)"
)
_PYRAMID_IR = {
    "kind": "pyramid",
    "base": "parallelogram",
    "base_vertices": ["A", "B", "C", "D"],
    "apex": "S",
    "foot": "O",
    "points": [
        {"name": "M", "kind": "midpoint", "of": ["A", "B"]},
        {"name": "N", "kind": "on_segment", "of": ["S", "D"], "ratio": 0.4},
    ],
    "segments": ["MC", "NC"],
}


class _DescribeFromImageLlm(_FakeLlm):
    """Describes the solid only when the original figure is attached to the request."""

    def __init__(self, proposal: QuestionEditProposal) -> None:
        super().__init__(proposal)
        self.describe_messages: list[dict[str, object]] | None = None

    async def create_structured_completion(self, messages, response_model, model=None, temperature=0.0):  # type: ignore[no-untyped-def]
        if "figure_ir" in response_model.model_fields:
            self.describe_messages = messages
            content = messages[1]["content"]
            sees_figure = isinstance(content, list) and any(
                part.get("type") == "image_url" for part in content
            )
            return response_model.model_validate(
                {
                    "figure_source": "Hình chóp S.ABCD.",
                    "figure_ir": _PYRAMID_IR if sees_figure else None,
                }
            )
        return await super().create_structured_completion(
            messages, response_model, model, temperature
        )


def test_redraw_requests_are_recognised() -> None:
    from app.services.exam_import.question_editor import asks_for_redraw

    for prompt in (
        "Vẽ lại hình cho rõ",
        "hình khó nhìn quá",
        "vẽ hình cho dễ nhìn",
        "Dựng lại hình chóp",
    ):
        assert asks_for_redraw(prompt), prompt
    for prompt in ("Rút gọn đề", "Thêm hình minh họa", "Đổi sang tự luận"):
        assert not asks_for_redraw(prompt), prompt


@pytest.mark.asyncio
async def test_redraw_reads_the_original_figure_and_replaces_it() -> None:
    proposal = QuestionEditProposal(
        content=_PYRAMID_STEM,
        question_type="ESSAY",
        explanation="Gọi E = MC ∩ BD, I = NE ∩ SO.",
        needs_visual=True,
    )
    llm = _DescribeFromImageLlm(proposal)
    store = _FakeStore({"imports/job/figures/fig.png": b"png-bytes"})
    result = await QuestionEditor(store, llm).edit(
        _command(
            prompt="Hình khó nhìn quá, vẽ lại hình",
            snapshot=QuestionEditSnapshot(
                content=_PYRAMID_STEM, question_type="ESSAY", choices=[]
            ),
        )
    )

    assert (
        llm.describe_messages is not None
    )  # the solid was described from the attached figure
    assert result.figure_action == "redraw"
    assert result.figure_source and '"base":"parallelogram"' in result.figure_source
    assert result.figure_preview_key and store.objects[
        result.figure_preview_key
    ].lstrip().startswith(b"<")
    # The drawn figure replaces the picture of the stem.
    assert "![" not in result.content
    assert result.content.startswith("Quan sát hình vẽ bên")


def _solid_snapshot() -> QuestionEditSnapshot:
    return QuestionEditSnapshot(
        content=(
            "Một bể chứa gồm phần thân là hình trụ bán kính đáy 6 dm, chiều cao 10 dm "
            "và phía trên là một nửa hình cầu cùng bán kính."
        ),
        question_type="TRUE_FALSE",
        choices=[],
        grade=9,
        chapter_name="Chương 10: Một số hình khối trong thực tiễn",
        lesson_name="Bài 32: Hình cầu",
        knowledge_name="Tính diện tích mặt cầu, thể tích hình cầu.",
    )


_HARDER_FIGURE_PROMPT = (
    "Tăng độ khó bài hình, giữ loại câu và loại hình của bài này: thêm 1-2 bước suy luận/dữ "
    "kiện thuộc kiến thức của chương này và các chương trước; vẽ hình mới theo đề mới."
)


@pytest.mark.asyncio
async def test_harder_figure_on_a_solid_keeps_the_solid() -> None:
    # "bài hình" in the chip must not turn a sphere question into a plane construction.
    llm = _FakeLlm(_proposal())
    editor = QuestionEditor(_FakeStore({}), llm)
    command = _command(
        prompt=_HARDER_FIGURE_PROMPT, snapshot=_solid_snapshot(), image_keys=[]
    )

    assert await editor._figure_first_source(command) is None

    await editor.edit(command)

    assert llm.messages is not None
    user = str(llm.messages[1]["content"])
    assert "KHÔNG đổi thành bài hình học phẳng" in user
    assert "Bài 32: Hình cầu" in user
    assert "Tính diện tích mặt cầu, thể tích hình cầu." in user
    assert "(hình học phẳng), figureSource viết theo mẫu" not in user  # no plane guide


def test_grade9_solids_chapter_has_its_own_scope() -> None:
    from app.services.assignment_generation.curriculum import (
        knowledge_scope,
        scope_rule,
    )

    scope = knowledge_scope(
        9, "Chương 10: Một số hình khối trong thực tiễn", "Bài 32: Hình cầu"
    )
    assert scope is not None and scope.name == "grade9_solids"
    rule = scope_rule(9, "Chương 10: Một số hình khối trong thực tiễn")
    assert "Trọng tâm:" in rule
    # Plane chapters of grade 9 still get their own stage.
    circle = knowledge_scope(9, "Chương 5: Đường tròn")
    assert circle is not None and circle.name == "grade9_circle"
