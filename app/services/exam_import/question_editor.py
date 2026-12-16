"""Edit one exam-import question with optional S3 images and a vision LLM."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import zipfile
from collections.abc import Sequence
from html import unescape
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Protocol, TypeVar
from uuid import UUID
from xml.etree import ElementTree

import pymupdf
from pydantic import BaseModel

from app.clients.openai_client import build_multimodal_user_content
from app.core.exceptions import AIServiceError
from app.schemas.question_edits import (
    MAX_QUESTION_EDIT_DOCX_CHARS,
    MAX_QUESTION_EDIT_IMAGES,
    MAX_QUESTION_EDIT_PDF_PAGES,
    QuestionEditProposal,
    QuestionEditRequested,
    QuestionEditSnapshot,
)
from app.services.exam_import.preview_generator import _PYMUPDF_EXECUTOR

if TYPE_CHECKING:
    from app.schemas.assignment_generation import QuestionKind

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_SYSTEM_PROMPT = """\
Bạn là trợ lý chỉnh một câu hỏi đề thi. Chỉ sửa đúng câu được gửi.

Quy tắc:
- Giữ markdown, công thức `$...$` (không thêm khoảng trắng trong delimiter), bảng `tabular`, và ảnh `![]()`.
- Giữ liên kết tài liệu `[tiêu đề](file.pdf|docx)` khi giáo viên không yêu cầu xóa.
- Không bịa URL ảnh mới. Không xóa `tabular` / `![]()` trừ khi giáo viên yêu cầu rõ.
- Không đổi điểm số. Không xuất trường score.
- questionType là MCQ (trắc nghiệm), TRUE_FALSE (đúng/sai) hoặc ESSAY (tự luận). GIỮ NGUYÊN loại câu
  hiện tại; chỉ đổi loại khi giáo viên yêu cầu rõ (ví dụ "đổi sang tự luận", "chuyển thành trắc nghiệm").
  Sửa đề, thêm hình, đổi thành bài hình, tăng độ khó KHÔNG phải là yêu cầu đổi loại câu.
- MCQ: ít nhất 2 phương án (thường 4: A, B, C, D), ít nhất 1 isCorrect. ESSAY: choices rỗng.
- TRUE_FALSE: content là phần dẫn chung; choices là 4 mệnh đề (label a, b, c, d), mỗi mệnh đề có isCorrect
  riêng (đúng/sai) theo lời giải. Không liệt kê mệnh đề trong content.
- MCQ và TRUE_FALSE không chia ý a), b), c) như bài tự luận: một câu hỏi, đáp án nằm ở choices.
- Khi đề đổi (số liệu, tên điểm, hình, ý hỏi) ở câu MCQ/TRUE_FALSE: viết lại phương án/mệnh đề cho khớp đề mới,
  có đúng một đáp án đúng với MCQ một đáp án, và đánh dấu isCorrect theo lời giải mới.
- orderIndex của phương án bắt đầu từ 1 (A=1, B=2, …), không dùng 0.
- Khi đổi sang MCQ: tách A/B/C/D sang choices. content (đề) không còn liệt kê A B C D. Mỗi choice.content chỉ là nội dung phương án, công thức bọc `$...$`.
- Nếu không chắc đáp án đúng, giữ isCorrect cũ và ghi warning ngắn.
- Phạm vi kiến thức: chỉ dùng kiến thức của chương/bài của câu (chapterName, lessonName) và các chương, lớp
  học trước; không thêm yếu tố của chương học sau, kể cả khi giáo viên muốn bài khó hơn hay thêm hình.
- Vật thể ghép từ khối tròn (trụ, nón, cầu, nửa cầu, vành trụ): đề và figureSource nêu đủ mọi khối,
  nói rõ khối nào ở trên/ở dưới (phễu: "phần dưới là hình nón, đỉnh chúc xuống dưới") và vị trí ghép
  ("mép trên của vành trùng với miệng phễu"). Khi hỏi diện tích cần sơn/phủ, liệt kê rõ mặt nào được
  tính, mặt nào không (mặt đáy, mặt hình vành khăn, phần thân bị che, mặt tiếp giáp) để chỉ có một đáp án.
- Bài nung chảy một khối rồi đúc thành khối khác: figureSource nêu cả hai khối (khối ban đầu trước),
  nói rõ khối mới đặc hay rỗng (rỗng thì cho độ dày) và thể tích giữ nguyên.
- Chỉ làm đúng yêu cầu trong prompt của giáo viên.
- Ảnh, trang PDF render, và đoạn trích DOCX đính kèm (nếu có) là ngữ cảnh của câu này.
- needsVisual = true khi giáo viên yêu cầu thêm/vẽ/kèm hình minh họa, hoặc câu sau khi sửa cần hình
  (ví dụ "như hình vẽ", hình học có nhiều bước dựng: tiếp tuyến, đường cao, giao điểm...). Khi đó KHÔNG tự
  chèn ảnh `![]()` và KHÔNG mô tả hình bằng chữ thay cho hình: hệ thống sẽ tự dựng hình từ đề.
  Đề phải nêu đủ dữ kiện để dựng hình (tên điểm, số đo). Ngược lại needsVisual = false.
- Khi needsVisual = true, trả thêm figureSource: các câu dựng hình khớp đúng với đề SAU KHI sửa
  (theo mẫu câu dựng được gửi kèm, nếu có). Khi câu không cần hình thì figureSource = null.
- explanation là lời giải của câu SAU KHI sửa. Khi đề, số liệu, tên điểm, phương án hoặc đáp án thay đổi:
  viết lại lời giải mới, đúng với đề mới và dẫn tới đáp án đúng; KHÔNG chép lại lời giải cũ.
  Chỉ giữ nguyên lời giải cũ khi giáo viên chỉ sửa lời văn và lời giải cũ vẫn đúng từng chi tiết.
  Mọi công thức trong lời giải (và trong đề, phương án) đều bọc `$...$`, ví dụ `$AH = \\frac{AB \\cdot AC}{BC}$`.
- Khi rút gọn hay viết lại đề: giữ đủ mọi dữ kiện và bước dựng (ví dụ "kẻ đường cao AH"); mọi điểm được
  hỏi hoặc dùng trong lời giải phải được giới thiệu trong đề.
"""

_EXPLANATION_PROMPT = """\
Bạn viết lời giải cho một câu hỏi toán đã được chỉnh sửa. Lời giải ngắn gọn, đúng, trình bày từng bước
bằng tiếng Việt, công thức bọc `$...$`. Chỉ dùng dữ kiện của câu hỏi được gửi. Với câu trắc nghiệm,
lời giải kết luận phương án đúng; nếu phương án đang đánh dấu sai thì vẫn giải đúng và nêu kết quả đúng.
"""


class _ExplanationDraft(BaseModel):
    explanation: str


_REKEY_PROMPT = """\
Bạn giải một câu hỏi toán đã được chỉnh sửa rồi xác định đáp án. Giải cẩn thận từng bước bằng tiếng Việt,
công thức bọc `$...$`, chỉ dùng dữ kiện của câu (và hình, nếu có). Trả về explanation (lời giải ngắn gọn,
kết luận rõ đáp án) và choices: mỗi phương án/mệnh đề với label đúng như được gửi và isCorrect theo lời
giải. Với câu trắc nghiệm một đáp án, chỉ đúng một phương án isCorrect = true.
"""


class _SolvedChoice(BaseModel):
    label: str
    is_correct: bool


class _SolvedKey(BaseModel):
    reasoning_effort: ClassVar[str] = "medium"
    explanation: str
    choices: list[_SolvedChoice]


def answer_needs_rekey(
    snapshot: QuestionEditSnapshot, proposal: QuestionEditProposal
) -> bool:
    """The edited MCQ/true-false item asks something new: its key must be solved again."""
    if normalize_question_type(snapshot.question_type) != proposal.question_type:
        return True
    if not _same_text(proposal.content, snapshot.content):
        return True
    old = [_plain(choice.content).casefold() for choice in snapshot.choices]
    new = [_plain(choice.content).casefold() for choice in proposal.choices]
    return old != new


_FIGURE_REMOVAL = re.compile(
    r"(?:bỏ|xóa|xoá|không\s+(?:cần|dùng|kèm))\s+(?:cái\s+)?(?:hình|sơ\s+đồ|đồ\s+thị)",
    re.IGNORECASE,
)

_FIGURE_REQUEST = re.compile(
    r"(?:thêm|kèm|chèn|tạo|vẽ|dựng|bổ\s+sung|cần)\s+(?:cho\s+(?:câu|đề)\s+(?:này\s+)?)?(?:một\s+|cái\s+)?"
    r"(?:hình(?:\s+(?:vẽ|minh\s+h[oọ]a))?|sơ\s+đồ|đồ\s+thị)"
    r"(?![\wÀ-ỹ]|\s+(?:học|chóp|hộp|lập|trụ|nón|cầu|thang|vuông|tròn|chữ|bình|thoi|tam|tứ|lăng)\b)",
    re.IGNORECASE,
)

# The teacher wants the figure the question already shows drawn again (clearer, from its own
# configuration): "vẽ lại hình", "hình khó nhìn quá", "vẽ hình cho rõ".
_REDRAW_REQUEST = re.compile(
    r"(?:vẽ|dựng|làm)\s+lại\s+(?:cái\s+|phần\s+)?(?:hình|sơ\s+đồ)"
    r"|(?:hình|sơ\s+đồ)(?:\s+vẽ)?[^.?!\n]{0,25}?(?:khó\s+nhìn|rối|xấu|mờ|không\s+rõ|chưa\s+rõ)"
    r"|vẽ\s+(?:hình|sơ\s+đồ)\s+(?:cho\s+)?(?:rõ|đẹp|dễ\s+nhìn)",
    re.IGNORECASE,
)
_MARKDOWN_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)[ \t]*\n?")


def asks_for_redraw(prompt: str | None) -> bool:
    """The teacher asks to draw the question's current figure again."""
    return bool(_REDRAW_REQUEST.search(prompt or ""))


def _asks_for_figure(prompt: str | None) -> bool:
    return bool(_FIGURE_REQUEST.search(prompt or "")) or asks_for_redraw(prompt)


def without_markdown_images(content: str) -> str:
    """The stem without its inline pictures: a redrawn figure replaces them."""
    return re.sub(r"\n{3,}", "\n\n", _MARKDOWN_IMAGE.sub("", content)).strip()


def wants_visual(
    prompt: str,
    proposal: QuestionEditProposal,
    original_content: str,
    *,
    has_figure: bool = False,
) -> bool:
    """Deterministic backstop for the LLM's needs_visual flag.

    A question that already shows a figure keeps one (redrawn from the edited data)
    unless the teacher asks to remove it.
    """
    from app.services.stem_visual.need_assessor import references_provided_visual

    if _FIGURE_REMOVAL.search(prompt or "") and not _asks_for_figure(prompt):
        return False
    if has_figure or proposal.needs_visual or _asks_for_figure(prompt):
        return True
    # The edit made the question point at a figure it did not refer to before.
    return references_provided_visual(
        proposal.content
    ) and not references_provided_visual(original_content)


def figure_action_for_edit(
    prompt: str,
    snapshot: QuestionEditSnapshot,
    new_content: str,
    *,
    needs_visual: bool,
    figure_source: str | None,
    had_figure: bool,
) -> tuple[str, str | None]:
    """What happens to the figure when the proposal is applied, and a note for the teacher.

    A figure is redrawn only when the edit changes what it shows; a wording edit keeps
    the current (approved) figure, so the teacher is not asked to review a new one.
    """
    from app.services.stem_visual.figure_edit_impact import (
        figure_edit_reasons,
        same_construction,
    )

    if had_figure and _FIGURE_REMOVAL.search(prompt or "") and not needs_visual:
        return "remove", None
    if not needs_visual:
        return "none", None
    if not had_figure:
        return "redraw", None
    if figure_source and not same_construction(figure_source, snapshot.figure_source):
        return "redraw", None
    if figure_source and snapshot.figure_source and snapshot.visual_role != "data":
        # Drawn from the same construction: redrawing gives the same picture.
        return "keep", None
    reasons = figure_edit_reasons(
        snapshot.content, new_content, snapshot.figure_source, snapshot.visual_role
    )
    if not reasons:
        return "keep", None
    if snapshot.visual_role == "data" and snapshot.figure_source:
        # The figure is drawn from its hidden data, which the proposal did not change:
        # redrawing would give the same picture.
        return "keep", (
            "Hình hiện tại chưa khớp đề mới: "
            + " ".join(reasons)
            + ' Hãy yêu cầu AI sửa cả dữ kiện hình (ví dụ: "sửa hình cho khớp đề").'
        )
    return "redraw", None


def _stem_with_figure_data(content: str, snapshot: QuestionEditSnapshot) -> str:
    """A figure-data question published without its figure must state the figure data."""
    source = (snapshot.figure_source or "").strip()
    if snapshot.visual_role != "data" or not source:
        return content
    from app.services.assignment_generation.figure_first import (
        remove_figure_references,
        stem_states_figure,
    )

    stem = remove_figure_references(content)
    if stem_states_figure(stem, source):
        return stem
    source = source if source.endswith((".", "!", "?")) else f"{source}."
    return f"{source} {stem}".strip()


FIGURE_SOURCE_ATTEMPTS = 4

_PLANE_CUES = re.compile(
    r"đường\s+tròn|tam\s+giác|tứ\s+giác|hình\s+(?:vuông|thang|chữ\s+nhật|bình\s+hành|thoi)|"
    r"tiếp\s+tuyến|dây\s+cung|\bdây\b|đường\s+cao|nội\s+tiếp|hình\s+học|bài\s+hình",
    re.IGNORECASE,
)

_RICHER_FIGURE = re.compile(
    r"bài\s+hình|khó\s+hơn|nâng\s+cao|thêm\s+(?:\d+\s*-\s*\d+\s+)?bước", re.IGNORECASE
)
_RICHER_FIGURE_RULE = (
    "Giáo viên muốn bài hình thật sự: thêm ít nhất 3 câu dựng mới so với câu hiện tại, gồm ít nhất "
    "hai loại yếu tố THUỘC PHẠM VI KIẾN THỨC của câu (ví dụ đường cao/hình chiếu, trung điểm, song "
    "song, phân giác, giao điểm; tiếp tuyến, cát tuyến, đường kính chỉ khi đã học đường tròn) để đề "
    "hỏi được nhiều bước suy luận.\n"
)

_FIGURE_FIRST_SYSTEM = """Bạn viết figureSource (các câu dựng hình) cho một câu toán hình học phẳng mà giáo viên muốn sửa.
Giữ kiến thức và số liệu của câu hiện tại; thêm hoặc đổi bước dựng đúng theo yêu cầu của giáo viên
(ví dụ đổi thành bài hình thì thêm tiếp tuyến, đường cao, giao điểm... để có ý hỏi nhiều bước).
Mọi điểm phải được dựng trước khi dùng. Mỗi câu đúng MỘT mẫu dưới đây, kết thúc bằng dấu chấm,
không dùng ký tự |, không có câu hỏi, lời giải, $ hay LaTeX. Tên điểm trong mẫu chỉ là ví dụ:
dùng tên điểm của câu hỏi; điểm mới đặt tên chưa dùng. Ví dụ "Kẻ CH vuông góc với AB tại H" dùng
cho đường vuông góc từ C đã có, nên từ tâm O thì viết "Kẻ OH vuông góc với AB tại H".
"""


class _FigureSourceDraft(BaseModel):
    figure_source: str
    # The stem, reworded only where one of its steps has no construction pattern.
    content: str | None = None


_FIGURE_IR_SYSTEM = """Bạn mô tả hình vẽ của đúng một câu hỏi toán bằng figure_ir (JSON theo lược đồ).
Mô tả đúng mọi khối, điểm, đoạn, vectơ, đường, miền tô mà đề dùng; giữ nguyên tên điểm và số đo
của đề, KHÔNG thêm số không có trong đề (số chưa cho thì bỏ trống, hình tự chọn tỉ lệ).
Khối tròn: liệt kê các phần từ trên xuống dưới trên cùng một trục (hướng đỉnh nón đúng như đề);
dải/vành quấn quanh thân thì đặt trong collars. Hai vật đặt cạnh nhau (nung chảy, đúc lại) thì
arrangement = side_by_side; vật nằm trong vật kia thì arrangement = inside.
figureSource là một-hai câu tiếng Việt tóm tắt hình, không có $ hay LaTeX. content = null trừ khi
phải sửa đề cho khớp hình."""

# Added when the figure the question shows is attached: its configuration, not its drawing.
_FROM_IMAGE_RULE = """
Ảnh đính kèm là hình vẽ gốc của câu này; giáo viên muốn vẽ lại cho rõ. Đọc từ ảnh mọi điểm, đoạn
nối (cả nét đứt) và thiết diện mà đề không nêu bằng lời, giữ đúng tên điểm trên ảnh. Điểm ở giữa
một cạnh: midpoint; điểm khác trên một đoạn: on_segment với ratio ước lượng theo ảnh; tâm đáy:
center (chân đường cao của chóp đều/đáy hình bình hành thì đặt foot); giao điểm của hai đường thẳng
cắt nhau: intersection. Chỉ lấy cấu hình (loại đáy, đỉnh, chân đường cao, điểm, đoạn), KHÔNG chép góc
nhìn hay tỉ lệ méo của ảnh: hệ thống tự chọn góc nhìn để các đường không chồng lên nhau. Số đo chỉ
lấy từ đề, không đọc số trên ảnh."""

_PLANE_FROM_IMAGE_RULE = (
    "\nẢnh đính kèm là hình vẽ gốc của câu này; giáo viên muốn vẽ lại cho rõ. Đọc từ ảnh các điểm "
    "và bước dựng mà đề không nêu bằng lời (giữ đúng tên điểm trên ảnh), viết chúng theo mẫu câu "
    "dựng. Số đo chỉ lấy từ đề, không đọc số trên ảnh."
)


def _figure_ir_kind(stem: str, old: str) -> str | None:
    """The description kind for a figure outside plane constructions, or None."""
    from app.services.assignment_generation.figure_first import is_plane_construction
    from app.services.figure_ir.codec import decode
    from app.services.figure_ir.detect import guess_kind

    described = decode(old)
    if described is not None:
        return described.kind
    if old and is_plane_construction(old):
        return None
    return guess_kind(stem)


_IR_DRAFT_MODELS: dict[str, type[_FigureSourceDraft]] = {}


def _figure_ir_draft_model(kind: str) -> type[_FigureSourceDraft]:
    from pydantic import Field, create_model

    from app.services.figure_ir.models import FAMILY_MODELS

    if kind not in _IR_DRAFT_MODELS:
        _IR_DRAFT_MODELS[kind] = create_model(
            f"_FigureSourceDraft{kind.capitalize()}",
            __base__=_FigureSourceDraft,
            figure_ir=(FAMILY_MODELS[kind] | None, Field(default=None)),  # type: ignore[index]
        )
    return _IR_DRAFT_MODELS[kind]


def _invented_numbers(
    stem: str, source: str, snapshot: QuestionEditSnapshot
) -> str | None:
    """A structured figure must use only the numbers of the question (None when it does)."""
    from app.services.figure_ir.check import invented
    from app.services.figure_ir.codec import decode, summary_of

    ir = decode(source)
    if ir is None:
        return None
    found = invented(ir, f"{stem} {summary_of(snapshot.figure_source)}")
    return (
        ("figure_ir có số không có trong đề: " + "; ".join(found[:4]))
        if found
        else None
    )


def _unknown_point_hint(reason: str, stem: str) -> str:
    """Name the fix when the model copied a point name from a pattern instead of the stem."""
    match = re.search(r"Điểm ([A-Z]'?) được dùng trước khi dựng", reason)
    if not match or re.search(rf"(?<![A-Za-z]){match.group(1)}(?![a-z])", stem):
        return ""
    return (
        f" Đề không có điểm {match.group(1)}: đó là tên trong mẫu, hãy thay bằng điểm của đề "
        "(ví dụ tâm đường tròn hoặc điểm đã dựng)."
    )


def _sentences(source: str) -> list[str]:
    return [
        part.strip() for part in re.split(r"(?<=\.)\s+", source.strip()) if part.strip()
    ]


async def _drawable_prefix(source: str, kind: QuestionKind) -> list[str]:
    """The longest run of leading sentences of ``source`` that a template draws."""
    sentences = _sentences(source)
    for end in range(len(sentences) - 1, 0, -1):
        if await _undrawable_reason(" ".join(sentences[:end]), kind) is None:
            return sentences[:end]
    return []


def _clean_source(source: str | None) -> str | None:
    cleaned = (source or "").replace("$", "").strip()
    return cleaned or None


def _question_kind(question_type: str) -> QuestionKind:
    from app.schemas.assignment_generation import QuestionKind

    kind = normalize_question_type(question_type)
    return (
        QuestionKind.MCQ
        if kind == "MCQ"
        else QuestionKind.TRUE_FALSE if kind == "TRUE_FALSE" else QuestionKind.ESSAY
    )


def normalize_question_type(question_type: str | None) -> str:
    """MCQ, TRUE_FALSE or ESSAY from any spelling the Backend or the editor uses."""
    folded = (question_type or "").strip().upper().replace("-", "_").replace(" ", "_")
    if folded in ("TRUE_FALSE", "TRUEFALSE", "TF"):
        return "TRUE_FALSE"
    if folded in ("ESSAY", "TU_LUAN"):
        return "ESSAY"
    return "MCQ"


_TYPE_CHANGE = re.compile(r"đổi|chuyển|biến|thành|sang|dạng", re.IGNORECASE)
_TO_ESSAY = re.compile(r"tự\s+luận", re.IGNORECASE)
_TO_TRUE_FALSE = re.compile(r"đúng\s*(?:/|-|hoặc|hay)?\s*sai", re.IGNORECASE)
_TO_MCQ = re.compile(
    r"trắc\s+nghiệm|\bTN\b|nhiều\s+lựa\s+chọn|4\s+phương\s+án", re.IGNORECASE
)
_TOGGLE = re.compile(r"↔|giữa\s+trắc\s+nghiệm\s+và\s+tự\s+luận", re.IGNORECASE)


def requested_question_type(prompt: str | None, current: str) -> str:
    """The question type the edited question must have.

    The current type stays unless the teacher asks for another one in words ("đổi sang tự
    luận", "chuyển thành câu đúng/sai"); harder figures or new data never change it.
    """
    text = prompt or ""
    if not _TYPE_CHANGE.search(text):
        return current
    if _TOGGLE.search(text):
        return "MCQ" if current == "ESSAY" else "ESSAY"
    wanted = [
        kind
        for kind, pattern in (
            ("TRUE_FALSE", _TO_TRUE_FALSE),
            ("ESSAY", _TO_ESSAY),
            ("MCQ", _TO_MCQ),
        )
        if pattern.search(text)
    ]
    others = [kind for kind in wanted if kind != current]
    if len(others) == 1:
        return others[0]
    return current


_TYPE_LABELS = {
    "MCQ": "trắc nghiệm nhiều lựa chọn (MCQ, 4 phương án A-D)",
    "TRUE_FALSE": "đúng/sai (TRUE_FALSE, 4 mệnh đề a-d, mỗi mệnh đề có isCorrect)",
    "ESSAY": "tự luận (ESSAY, choices rỗng)",
}


def _type_ok(proposal: QuestionEditProposal, target: str) -> bool:
    if proposal.question_type != target:
        return False
    if target == "ESSAY":
        return not proposal.choices
    if len(proposal.choices) < 2:
        return False
    return target == "TRUE_FALSE" or any(
        choice.is_correct for choice in proposal.choices
    )


async def _undrawable_reason(source: str, kind: QuestionKind) -> str | None:
    """Why no template can draw ``source``; None when one can."""
    from app.services.assignment_generation.figure_first import (
        figure_domain,
        figure_parse_feedback,
        is_plane_construction,
    )
    from app.services.figure_ir.codec import MARKER
    from app.services.stem_visual.templates.figure_ir import parse_figure_ir_evidence

    if MARKER in source:
        evidence = parse_figure_ir_evidence(source)
        return (
            None if evidence.ir_json else (evidence.reason or "figure_ir không hợp lệ.")
        )

    try:
        if await figure_domain(source, kind) is not None:
            return None
    except Exception:  # noqa: BLE001 - a crashing parser is an undrawable source
        logger.exception("Question edit figure check failed")
    return figure_parse_feedback(source) or (
        "Có câu dựng không đúng mẫu."
        if is_plane_construction(source)
        else "Không khớp mẫu dựng hình nào; viết lại từng câu theo đúng mẫu."
    )


async def render_figure_preview(
    proposal: QuestionEditProposal, figure_source: str | None, visual_role: str
) -> bytes | None:
    """SVG of the figure the applied proposal will get (same deterministic templates)."""
    from app.schemas.assignment_generation import QuestionKind, VerificationStatus
    from app.schemas.stem_visual import (
        FinalQuestionSnapshot,
        SnapshotMcqChoice,
        SnapshotTrueFalseStatement,
        VisualPolicy,
    )
    from app.services.stem_visual.native_svg_renderer import NativeSvgRenderer
    from app.services.stem_visual.pipeline import StemVisualPipeline
    from app.services.stem_visual.snapshot_adapter import (
        compute_canonical_snapshot_hash,
    )

    choices = tuple(
        SnapshotMcqChoice(label=choice.label or chr(65 + index), content=choice.content)
        for index, choice in enumerate(proposal.choices)
    )
    is_mcq = proposal.question_type == "MCQ" and len(choices) >= 2
    correct = tuple(
        choice.label
        for choice, original in zip(choices, proposal.choices, strict=True)
        if original.is_correct
    )
    answer = (proposal.explanation or "").strip() or "Xem lời giải."
    is_true_false = (
        proposal.question_type == "TRUE_FALSE" and len(proposal.choices) >= 2
    )
    statements = (
        tuple(
            SnapshotTrueFalseStatement(
                id=choice.label or chr(ord("a") + index),
                content=choice.content,
                is_correct=choice.is_correct,
            )
            for index, choice in enumerate(proposal.choices)
        )
        if is_true_false
        else ()
    )
    snapshot = FinalQuestionSnapshot(
        job_id="question-edit-preview",
        sequence=1,
        question_type=(
            QuestionKind.MCQ
            if is_mcq
            else QuestionKind.TRUE_FALSE if is_true_false else QuestionKind.ESSAY
        ),
        stem=proposal.content,
        choices=choices if is_mcq else (),
        correct_labels=(correct or (choices[0].label,)) if is_mcq else (),
        statements=statements,
        final_answer="" if is_mcq or is_true_false else answer,
        solution=answer if is_mcq or is_true_false else "",
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="pending",
        figure_source=figure_source,
        visual_role=visual_role,
    )
    snapshot = snapshot.model_copy(
        update={"snapshot_hash": compute_canonical_snapshot_hash(snapshot)}
    )
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    if result.spec is None:
        return None
    rendered = NativeSvgRenderer().render(result.spec)
    return rendered.output_bytes if rendered.is_successful else None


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
        figure_model: str | None = None,
    ) -> None:
        self._storage = storage
        self._llm = llm
        self._max_images = max_images
        # Figure edits need the stronger model the assignment generator draws with.
        self._figure_model = figure_model or None

    async def edit(self, command: QuestionEditRequested) -> QuestionEditProposal:
        """Download up to ``max_images`` and return a structured proposal.

        Missing S3 objects are skipped. If every image is missing the call
        continues as text-only. PDF attachments are rendered as page images;
        DOCX attachments contribute extracted text in the prompt.
        """
        images, document_notes = await self._load_attachments(command)
        current_type = normalize_question_type(command.snapshot.question_type)
        target_type = requested_question_type(command.prompt, current_type)
        user_text = _build_user_prompt(command, document_notes) + (
            f"\n\nLoại câu sau khi sửa: {_TYPE_LABELS[target_type]}"
            + (
                " (giữ nguyên loại câu hiện tại)."
                if target_type == current_type
                else " (giáo viên yêu cầu đổi loại)."
            )
        )
        # Figure first, as when generating: settle a drawable construction, then write the
        # stem and solution around it (a stem written first rarely fits the templates).
        settled_source = await self._figure_first_source(command)
        if (
            not settled_source
            and _RICHER_FIGURE.search(command.prompt or "")
            and _solid_question(command.snapshot)
        ):
            user_text += _RICHER_SOLID_RULE
        if settled_source:
            user_text += (
                "\n\nDữ kiện hình ĐÃ CHỐT (vẽ được, figureSource): "
                f"{settled_source}\nViết đề nêu đúng và đủ các bước dựng, tên điểm và số đo này "
                "theo thứ tự (lời văn, công thức bọc $...$), rồi câu hỏi theo yêu cầu của giáo viên "
                "và lời giải đúng với hình này. needsVisual = true, figureSource = đúng chuỗi trên."
                + (
                    (
                        " Đặt 2-3 ý hỏi a), b), c) dùng chính các điểm mới dựng (chứng minh một tính "
                        "chất, rồi một hệ thức, rồi tính một độ dài/góc), mỗi ý có lời giải."
                        if target_type == "ESSAY"
                        else " Giữ câu "
                        + _TYPE_LABELS[target_type]
                        + ": một câu hỏi cần nhiều bước suy luận trên các điểm mới dựng, đáp án "
                        "là một giá trị số duy nhất; viết lại các lựa chọn cho khớp."
                    )
                    if _RICHER_FIGURE.search(command.prompt or "")
                    else ""
                )
            )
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
        snapshot = command.snapshot
        figure_work = bool(
            snapshot.has_figure
            or snapshot.figure_source
            or _asks_for_figure(command.prompt)
        )
        figure_model = self._figure_model if figure_work else None
        proposal = await self._llm.create_structured_completion(
            messages, QuestionEditProposal, model=figure_model
        )
        proposal, type_warning = await self._keep_question_type(
            messages, proposal, target_type, figure_model
        )
        if settled_source:
            proposal = proposal.model_copy(
                update={"needs_visual": True, "figure_source": settled_source}
            )
        needs_visual = wants_visual(
            command.prompt,
            proposal,
            snapshot.content,
            has_figure=snapshot.has_figure or bool(snapshot.figure_source),
        )
        # A redraw reads the configuration (points, segments) off the figure the question shows.
        redraw = asks_for_redraw(command.prompt)
        figure_source, figure_warning, drawable_stem = (
            await self._drawable_figure_source(
                command, proposal, needs_visual, images if redraw else (), redraw=redraw
            )
        )
        if drawable_stem:
            # The figure could only be drawn after rewording a step of the stem.
            proposal = proposal.model_copy(update={"content": drawable_stem})
            figure_warning = "AI đã viết lại một bước dựng trong đề để vẽ được hình; kiểm tra lại lời giải."
        # The figure the students will see: the redrawn one, else the current one when the AI kept it.
        drawn_from = (
            figure_source
            if figure_source or proposal.figure_source
            else snapshot.figure_source
        )
        figure_for_answer = drawn_from if needs_visual else None
        rekey_warning: str | None = None
        rekeyed = False
        if proposal.question_type in ("MCQ", "TRUE_FALSE") and answer_needs_rekey(
            snapshot, proposal
        ):
            # The question changed: its key is solved again, as an essay gets a new barem.
            solved, rekey_warning = await self._rekey_choices(
                proposal, figure_for_answer
            )
            rekeyed = solved is not proposal
            proposal = solved
        answer_warning = (
            figure_answer_warning(proposal, drawn_from) if needs_visual else None
        )
        if rekeyed and (proposal.explanation or "").strip():
            explanation, explanation_warning = proposal.explanation, None
        else:
            explanation, explanation_warning = await self._current_explanation(
                snapshot, proposal, figure_for_answer
            )
        had_figure = snapshot.has_figure or bool(snapshot.figure_source)
        figure_action, action_warning = figure_action_for_edit(
            command.prompt,
            snapshot,
            proposal.content,
            needs_visual=needs_visual,
            figure_source=figure_source,
            had_figure=had_figure,
        )
        content = proposal.content
        if figure_action == "remove":
            content = _stem_with_figure_data(content, snapshot)
        preview_key: str | None = None
        if figure_action == "redraw":
            preview_key = await self._store_figure_preview(
                command, proposal, figure_source
            )
            if preview_key is None:
                # Nothing could be drawn: do not promise a figure the teacher would then see fail.
                figure_action = "keep" if had_figure else "none"
                action_warning = (
                    "Chưa dựng được hình cho đề này; "
                    + (
                        "hình hiện tại được giữ."
                        if had_figure
                        else "đề được áp dụng không kèm hình."
                    )
                    + " Hãy thử nêu rõ tên điểm, số đo và các bước dựng."
                )
                figure_source = None
        if figure_action == "redraw":
            # The drawn figure replaces the picture the stem showed, never sits beside it.
            content = without_markdown_images(content)
        warning = (
            " ".join(
                part
                for part in (
                    proposal.warning,
                    type_warning,
                    rekey_warning,
                    figure_warning,
                    action_warning,
                    answer_warning,
                    explanation_warning,
                )
                if part
            )
            or None
        )
        return proposal.model_copy(
            update={
                "content": content,
                "needs_visual": needs_visual,
                "figure_source": figure_source,
                "figure_action": figure_action,
                "figure_preview_key": preview_key,
                "warning": warning,
                "explanation": explanation,
            }
        )

    async def _keep_question_type(
        self,
        messages: list[dict[str, object]],
        proposal: QuestionEditProposal,
        target: str,
        figure_model: str | None,
    ) -> tuple[QuestionEditProposal, str | None]:
        """Ask once more when the model changed the question type the teacher did not ask to change."""
        if _type_ok(proposal, target):
            return proposal, None
        retry: list[dict[str, object]] = [
            *messages,
            {"role": "assistant", "content": proposal.model_dump_json(by_alias=True)},
            {
                "role": "user",
                "content": (
                    f"Sai loại câu: câu này phải là {_TYPE_LABELS[target]}. Giữ đúng nội dung đã sửa, "
                    "trả lại JSON với questionType = "
                    f"{target}"
                    + (
                        ", choices rỗng, phần lời giải/đáp án viết vào explanation."
                        if target == "ESSAY"
                        else ", choices đầy đủ (mỗi lựa chọn bọc công thức $...$) và isCorrect đúng theo lời giải."
                    )
                ),
            },
        ]
        try:
            again = await self._llm.create_structured_completion(
                retry, QuestionEditProposal, model=figure_model
            )
        except AIServiceError:
            logger.exception("Question edit type retry failed target_type=%s", target)
            again = None
        if again is not None and _type_ok(again, target):
            return again, None
        if target == "ESSAY" and proposal.question_type != "ESSAY":
            return (
                proposal.model_copy(update={"question_type": "ESSAY", "choices": []}),
                None,
            )
        return proposal, (
            "AI chưa giữ được loại câu ban đầu; kiểm tra lại loại câu và các lựa chọn trước khi áp dụng."
        )

    async def _rekey_choices(
        self, proposal: QuestionEditProposal, figure_source: str | None
    ) -> tuple[QuestionEditProposal, str | None]:
        """Solve the edited MCQ/true-false item and key its choices from that solution."""
        true_false = proposal.question_type == "TRUE_FALSE"
        labels = [
            (
                choice.label
                or (chr(ord("a") + index) if true_false else chr(ord("A") + index))
            )
            for index, choice in enumerate(proposal.choices)
        ]
        listed = "\n".join(
            f"{label}. {choice.content}"
            for label, choice in zip(labels, proposal.choices, strict=True)
        )
        figure = f"\n\nHình vẽ dựng theo: {figure_source}" if figure_source else ""
        try:
            solved = await self._llm.create_structured_completion(
                [
                    {"role": "system", "content": _REKEY_PROMPT},
                    {
                        "role": "user",
                        "content": (
                            f"Loại câu: {'đúng/sai (xét từng mệnh đề)' if true_false else 'trắc nghiệm'}\n"
                            f"Câu hỏi:\n{proposal.content}\n\n"
                            f"{'Mệnh đề' if true_false else 'Phương án'}:\n{listed}{figure}"
                        ),
                    },
                ],
                _SolvedKey,
                model=self._figure_model,
            )
        except AIServiceError:
            logger.exception("Question edit answer rekey failed")
            return (
                proposal,
                "AI chưa giải lại được đáp án cho đề mới; hãy kiểm tra đáp án trước khi áp dụng.",
            )
        verdicts = {
            item.label.strip().casefold(): item.is_correct for item in solved.choices
        }
        if not all(label.casefold() in verdicts for label in labels):
            return (
                proposal,
                "AI chưa giải lại được đáp án cho đề mới; hãy kiểm tra đáp án trước khi áp dụng.",
            )
        keyed = [verdicts[label.casefold()] for label in labels]
        if not true_false and not any(keyed):
            return proposal, (
                "Theo lời giải của AI, không phương án nào đúng; hãy sửa lại các phương án."
            )
        changed = [
            label
            for label, old, new in zip(labels, proposal.choices, keyed, strict=True)
            if old.is_correct != new
        ]
        choices = [
            choice.model_copy(update={"is_correct": verdict})
            for choice, verdict in zip(proposal.choices, keyed, strict=True)
        ]
        explanation = solved.explanation.strip() or proposal.explanation
        warning = (
            "Đáp án đã được AI giải lại theo đề mới (đổi ở "
            + ", ".join(changed)
            + "); hãy kiểm tra trước khi áp dụng."
            if changed
            else None
        )
        return (
            proposal.model_copy(
                update={"choices": choices, "explanation": explanation}
            ),
            warning,
        )

    async def _figure_first_source(self, command: QuestionEditRequested) -> str | None:
        """A drawable plane construction for a figure the teacher asks for, or None.

        Only for a request that adds or changes a plane-geometry figure; a figure kept as
        it is, a removal, or another kind of figure goes through the usual edit.
        """
        prompt = command.prompt or ""
        snapshot = command.snapshot
        if not _FIGURE_REQUEST.search(prompt) or _FIGURE_REMOVAL.search(prompt):
            return None
        from app.services.assignment_generation.figure_first import (
            is_plane_construction,
        )
        from app.services.assignment_generation.figures.catalog import FIGURE_FAMILIES

        old = (snapshot.figure_source or "").strip()
        if old and not is_plane_construction(old):
            return None
        # A solid question keeps its solid: "bài hình" in the prompt does not make it plane.
        if _solid_question(snapshot):
            return None
        if not old and not _PLANE_CUES.search(f"{snapshot.content} {prompt}"):
            return None
        kind = _question_kind(snapshot.question_type)
        source: str | None = None
        reason = ""
        tried: list[str] = []
        for attempt in range(FIGURE_SOURCE_ATTEMPTS):
            retry = (
                f"Bản trước: {source}\nLỗi khi dựng hình: {reason}"
                f"{_unknown_point_hint(reason, snapshot.content)}\n"
                "Chỉ sửa câu gây lỗi (hoặc bỏ nó), giữ nguyên các câu khác, không thêm câu mới.\n"
                if source
                else ""
            )
            try:
                draft = await self._llm.create_structured_completion(
                    [
                        {
                            "role": "system",
                            "content": _FIGURE_FIRST_SYSTEM
                            + FIGURE_FAMILIES["plane_geometry"].guide
                            + "\n"
                            + _edit_scope_rule(snapshot),
                        },
                        {
                            "role": "user",
                            "content": (
                                f"Yêu cầu của giáo viên: {prompt.strip()}\n"
                                f"Câu hiện tại: {snapshot.content}\n"
                                + (f"Dữ kiện hình hiện tại: {old}\n" if old else "")
                                + retry
                                + (
                                    _RICHER_FIGURE_RULE
                                    if _RICHER_FIGURE.search(prompt)
                                    else ""
                                )
                                + "Viết figureSource của câu SAU KHI sửa."
                            ),
                        },
                    ],
                    _FigureSourceDraft,
                    temperature=0.4,
                    model=self._figure_model,
                )
            except AIServiceError:
                logger.exception(
                    "Question edit figure-first source failed edit_id=%s",
                    command.edit_id,
                )
                return None
            source = _clean_source(draft.figure_source)
            if not source:
                continue
            reason = _edit_scope_feedback(source, snapshot)
            if reason:
                # Drawn with a later chapter's knowledge: never offered, rewritten with the reason.
                logger.info(
                    "Question edit figure-first out of scope edit_id=%s attempt=%s reason=%s",
                    command.edit_id,
                    attempt,
                    reason,
                )
                continue
            tried.append(source)
            reason = await _undrawable_reason(source, kind) or ""
            if not reason:
                return source
            logger.info(
                "Question edit figure-first not drawable edit_id=%s attempt=%s reason=%s source=%s",
                command.edit_id,
                attempt,
                reason,
                source,
            )
        # Every try broke at some step: keep the longest drawable start that still adds to the figure.
        floor = len(_sentences(old)) + 1 if old else 2
        best: list[str] = []
        for candidate in tried:
            prefix = await _drawable_prefix(candidate, kind)
            if len(prefix) > len(best):
                best = prefix
        return " ".join(best) if len(best) >= floor else None

    async def _drawable_figure_source(
        self,
        command: QuestionEditRequested,
        proposal: QuestionEditProposal,
        needs_visual: bool,
        images: Sequence[tuple[str, bytes]] = (),
        *,
        redraw: bool = False,
    ) -> tuple[str | None, str | None, str | None]:
        """A figure source that a template can draw, rewritten until it is (or None).

        The first proposal often words a construction outside the template grammar; the
        figure would then be drawn from the stem and fail. The model gets the parser's
        reason and writes the construction again, up to ``FIGURE_SOURCE_ATTEMPTS`` times.
        A wording edit of a question that already has a figure needs no new source.
        The rewrite may reword a step of the stem that no pattern draws; that stem comes
        back third (None when the stem is kept). ``redraw``: the teacher asks to draw the
        current figure again, so a source is written even when the stem is unchanged, read
        off ``images`` (the figure the question shows).
        """
        if not needs_visual:
            return None, None, None
        from app.services.stem_visual.figure_edit_impact import figure_edit_reasons

        snapshot = command.snapshot
        source = _clean_source(proposal.figure_source)
        had_figure = snapshot.has_figure or bool(snapshot.figure_source)
        if (
            not source
            and had_figure
            and not redraw
            and not figure_edit_reasons(
                snapshot.content,
                proposal.content,
                snapshot.figure_source,
                snapshot.visual_role,
            )
        ):
            return None, None, None
        kind = _question_kind(proposal.question_type)
        reason = "Chưa có figureSource."
        content: str | None = None
        for attempt in range(FIGURE_SOURCE_ATTEMPTS):
            if source:
                problem = (
                    await _undrawable_reason(source, kind)
                    or _invented_numbers(content or proposal.content, source, snapshot)
                    or _stem_mismatch(content or proposal.content, source)
                )
                if problem is None:
                    return source, None, content
                reason = problem
                logger.info(
                    "Question edit figure source not drawable edit_id=%s attempt=%s reason=%s source_chars=%s",
                    command.edit_id,
                    attempt,
                    reason,
                    len(source),
                )
            if attempt == FIGURE_SOURCE_ATTEMPTS - 1:
                break
            draft = await self._rewrite_figure_source(
                command, proposal, content or proposal.content, source, reason, images
            )
            if draft is None:
                break
            source = _clean_source(draft.figure_source)
            if draft.content and draft.content.strip() != proposal.content.strip():
                content = draft.content.strip()
        return (
            None,
            ("AI chưa viết được dữ kiện hình theo mẫu dựng hình được hỗ trợ."),
            None,
        )

    async def _rewrite_figure_source(
        self,
        command: QuestionEditRequested,
        proposal: QuestionEditProposal,
        stem: str,
        previous: str | None,
        reason: str,
        images: Sequence[tuple[str, bytes]] = (),
    ) -> _FigureSourceDraft | None:
        from app.services.assignment_generation.figure_first import (
            is_plane_construction,
        )
        from app.services.assignment_generation.figures.catalog import FIGURE_FAMILIES

        old = (command.snapshot.figure_source or "").strip()
        ir_kind = _figure_ir_kind(stem, old)
        if ir_kind is not None:
            return await self._describe_figure(
                command, stem, previous, reason, ir_kind, images
            )
        if old and not is_plane_construction(old):
            grammar = (
                f"Giữ đúng dạng câu (từ khóa, cách viết số) của dữ kiện hình cũ: {old}"
            )
        else:
            # "|" in the guide only separates alternative patterns.
            grammar = (
                f"{FIGURE_FAMILIES['plane_geometry'].guide}\n"
                "Mỗi câu dựng kết thúc bằng dấu chấm, không dùng ký tự |."
            )
        text = (
            f"Đề bài: {stem}\n"
            f"Bản figureSource trước: {previous or '(không có)'}\n"
            f"Lỗi khi dựng hình: {reason}{_unknown_point_hint(reason, stem)}\n"
            "Viết lại figureSource: dựng mọi điểm trước khi dùng, giữ đúng tên điểm "
            "và số đo của đề."
        )
        try:
            draft = await self._llm.create_structured_completion(
                [
                    {
                        "role": "system",
                        "content": (
                            "Bạn viết figureSource (dữ kiện dựng hình) cho đúng một câu hỏi toán: "
                            "dựng lại đúng các điểm, bước dựng và số đo của đề, theo thứ tự, chỉ "
                            "bằng các mẫu câu được cho. figureSource không có câu hỏi, lời giải, "
                            "$ hay LaTeX. Nếu một bước dựng của đề không có mẫu nào, đổi nó thành "
                            "bước tương đương gần nhất có mẫu và trả content là đề đã viết lại "
                            "cho khớp (giữ nguyên các ý hỏi, số liệu và cách viết công thức); "
                            "không phải đổi gì thì content = null.\n"
                            "Tên điểm trong mẫu chỉ là ví dụ: luôn dùng tên điểm của đề (đường "
                            'vuông góc từ tâm O: "Kẻ OH vuông góc với AB tại H").\n'
                            + grammar
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            build_multimodal_user_content(
                                text + _PLANE_FROM_IMAGE_RULE, list(images)
                            )
                            if images
                            else text
                        ),
                    },
                ],
                _FigureSourceDraft,
                model=self._figure_model,
            )
        except AIServiceError:
            logger.exception(
                "Question edit figure source rewrite failed edit_id=%s", command.edit_id
            )
            return None
        return draft

    async def _describe_figure(
        self,
        command: QuestionEditRequested,
        stem: str,
        previous: str | None,
        reason: str,
        kind: str,
        images: Sequence[tuple[str, bytes]] = (),
    ) -> _FigureSourceDraft | None:
        """A structured description of a solid, coordinate or graph figure (figure_ir).

        With ``images`` (the figure the question shows) the description also reads the
        points and segments the stem leaves to the picture ("quan sát hình vẽ bên").
        """
        from app.services.figure_ir.codec import encode, summary_of
        from app.services.figure_ir.models import FigureIR

        old = summary_of(command.snapshot.figure_source)
        text = (
            f"Đề bài: {stem}\n"
            + (f"Dữ kiện hình cũ: {old}\n" if old else "")
            + f"Bản trước: {summary_of(previous) or '(không có)'}\n"
            f"Lỗi khi dựng hình: {reason}\n"
            "Viết figureSource (một-hai câu tóm tắt hình) và figure_ir mô tả đúng hình."
        )
        try:
            draft = await self._llm.create_structured_completion(
                [
                    {"role": "system", "content": _FIGURE_IR_SYSTEM},
                    {
                        "role": "user",
                        "content": (
                            build_multimodal_user_content(
                                text + _FROM_IMAGE_RULE, list(images)
                            )
                            if images
                            else text
                        ),
                    },
                ],
                _figure_ir_draft_model(kind),
                model=self._figure_model,
            )
        except AIServiceError:
            logger.exception("Question edit figure description failed")
            return None
        body = getattr(draft, "figure_ir", None)
        if body is None:
            return draft
        try:
            ir = FigureIR.model_validate({"kind": kind, kind: body.model_dump()})
        except ValueError:
            return draft
        # Encoded even when incomplete: the next check names what is missing.
        return _FigureSourceDraft(figure_source=encode(ir), content=draft.content)

    async def _store_figure_preview(
        self,
        command: QuestionEditRequested,
        proposal: QuestionEditProposal,
        figure_source: str | None,
    ) -> str | None:
        """Draw the figure of the proposal and store the SVG; None when it cannot be drawn."""
        # Exactly what applying draws: the new source, else the edited stem itself (never the old figure).
        put = getattr(self._storage, "put_bytes", None)
        if put is None:
            return None
        role = "scaffold" if figure_source else "none"
        try:
            svg = await render_figure_preview(proposal, figure_source, role)
            if svg is None:
                return None
            key = f"question-edits/{command.job_id}/{command.edit_id}/figure.svg"
            await put(key, svg, "image/svg+xml")
            return key
        except Exception:  # noqa: BLE001 - no preview, no promised figure
            logger.exception(
                "Question edit figure preview failed edit_id=%s", command.edit_id
            )
            return None

    async def _current_explanation(
        self,
        snapshot: QuestionEditSnapshot,
        proposal: QuestionEditProposal,
        figure_source: str | None,
    ) -> tuple[str | None, str | None]:
        """The proposal's solution, rewritten when it still belongs to the question before the edit.

        Returns (explanation, warning). An empty explanation replaces a stale one, so the old
        solution is never applied to the new question.
        """
        if not explanation_is_stale(snapshot, proposal, figure_source):
            return proposal.explanation, None
        choices = "\n".join(
            f"{choice.label or chr(ord('A') + index)}. {choice.content}"
            + (" (đang đánh dấu đúng)" if choice.is_correct else "")
            for index, choice in enumerate(proposal.choices)
        )
        figure = f"\n\nHình vẽ dựng theo: {figure_source}" if figure_source else ""
        question = f"Câu hỏi:\n{proposal.content}" + (
            f"\n\nPhương án:\n{choices}" if choices else ""
        )
        try:
            draft = await self._llm.create_structured_completion(
                [
                    {"role": "system", "content": _EXPLANATION_PROMPT},
                    {"role": "user", "content": f"{question}{figure}"},
                ],
                _ExplanationDraft,
            )
            rewritten = draft.explanation.strip()
        except AIServiceError:
            logger.exception("Question edit explanation rewrite failed")
            rewritten = ""
        if rewritten and not _same_text(rewritten, snapshot.explanation):
            return rewritten, None
        return (
            "",
            "Lời giải cũ không còn khớp với đề mới và AI chưa viết lại được; hãy viết lại lời giải.",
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


_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_NAMES = re.compile(r"(?<![A-Za-zÀ-ỹ])[A-Z]{1,4}(?![A-Za-zÀ-ỹ])")
_POINT_GROUP = re.compile(r"(?<![A-Za-zÀ-ỹ])[A-Z]{2,4}(?![A-Za-zÀ-ỹ])")


def _plain(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("$", " ")).strip()


def _same_text(left: str | None, right: str | None) -> bool:
    return _plain(left).casefold() == _plain(right).casefold()


def _signature(content: str, keyed: list[str]) -> tuple[frozenset[str], frozenset[str]]:
    """Numbers and point letters of a question and its keyed answer."""
    text = _plain(" ".join([content, *keyed]))
    numbers = frozenset(number.replace(",", ".") for number in _NUMBER.findall(text))
    letters = frozenset("".join(_NAMES.findall(text)))
    return numbers, letters


def explanation_is_stale(
    snapshot: QuestionEditSnapshot,
    proposal: QuestionEditProposal,
    figure_source: str | None = None,
) -> bool:
    """Whether the proposed solution still describes the question before the edit.

    Stale when the question changed (numbers, points or keyed answer) and the solution is empty
    or copied from before, or when the solution names points the edited question does not have.
    """
    old = _signature(
        snapshot.content, [c.content for c in snapshot.choices if c.is_correct]
    )
    new = _signature(
        proposal.content, [c.content for c in proposal.choices if c.is_correct]
    )
    explanation = proposal.explanation or ""
    if old != new and (
        not explanation.strip() or _same_text(explanation, snapshot.explanation)
    ):
        return True
    solution = explanation if explanation.strip() else snapshot.explanation or ""
    question_text = " ".join(
        [proposal.content, figure_source or "", *(c.content for c in proposal.choices)]
    )
    known = set("".join(_NAMES.findall(_plain(question_text))))
    used = set("".join(_POINT_GROUP.findall(_plain(solution))))
    return bool(used - known)


def _number(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def figure_answer_warning(
    proposal: QuestionEditProposal, figure_source: str | None
) -> str | None:
    """Warn when the keyed choice of a proposed MCQ disagrees with the figure it will be drawn with.

    The key is left as proposed: the teacher sees the warning on the proposal and decides.
    """
    from app.services.assignment_generation.figure_checks import (
        answer_matches,
        expected_figure_value,
    )

    if proposal.question_type != "MCQ" or not figure_source:
        return None
    keyed = [choice for choice in proposal.choices if choice.is_correct]
    if len(keyed) != 1:
        return None
    found = expected_figure_value(proposal.content, figure_source)
    if found is None:
        return None
    quantity, expected = found
    if answer_matches(keyed[0].content, expected) is not False:
        return None

    def label(index: int) -> str:
        return proposal.choices[index].label or chr(ord("A") + index)

    if quantity.kind == "angle":
        stated = f"góc {''.join(quantity.points)} = {_number(expected)}°"
    else:
        stated = f"{''.join(quantity.points)} = {_number(expected)}"
    right = [
        label(index)
        for index, choice in enumerate(proposal.choices)
        if not choice.is_correct and answer_matches(choice.content, expected)
    ]
    advice = (
        f"Phương án {right[0]} mới đúng."
        if right
        else "Không phương án nào đúng; hãy sửa lại các phương án."
    )
    keyed_label = label(proposal.choices.index(keyed[0]))
    return f"Đáp án {keyed_label} không khớp với hình: theo dữ kiện, {stated}. {advice}"


def _edit_scope_rule(snapshot: QuestionEditSnapshot) -> str:
    from app.services.assignment_generation.curriculum import scope_rule

    rule = scope_rule(snapshot.grade, snapshot.chapter_name, snapshot.lesson_name)
    lesson = (snapshot.lesson_name or "").strip()
    knowledge = (snapshot.knowledge_name or "").strip()
    if not (lesson or knowledge):
        return rule
    return (
        rule
        + "Câu sau khi sửa vẫn kiểm tra kiến thức trọng tâm"
        + (f" của {lesson}" if lesson else "")
        + (f" (yêu cầu cần đạt: {knowledge})" if knowledge else "")
        + "; kiến thức của chương trước chỉ là công cụ tính toán, KHÔNG đổi thành dạng bài "
        "của chương khác.\n"
    )


def _solid_question(snapshot: QuestionEditSnapshot) -> bool:
    """The question is about solids (cylinder, cone, sphere, pyramid...), not a plane figure."""
    from app.services.assignment_generation.curriculum import knowledge_scope
    from app.services.figure_ir.detect import guess_kind

    scope = knowledge_scope(snapshot.grade, snapshot.chapter_name, snapshot.lesson_name)
    if scope is not None and scope.name.endswith("_solids"):
        return True
    for text in (snapshot.content, snapshot.lesson_name, snapshot.chapter_name):
        kind = guess_kind(text or "")
        if kind:
            return kind in ("round", "solid")
    return False


_SOLID_FIGURE_GUIDE = (
    "Nếu câu sau khi sửa cần hình (hình khối: trụ, nón, cầu, chóp, lăng trụ hoặc vật thể ghép), "
    "giữ đúng loại khối của câu; figureSource là một-hai câu tiếng Việt tóm tắt vật thể: liệt kê "
    "các khối từ trên xuống dưới cùng số đo đề đã cho (bán kính, chiều cao, độ dày), không có $ "
    "hay LaTeX. KHÔNG đổi thành hình học phẳng (đường tròn, tiếp tuyến, tam giác).\n"
)
_RICHER_SOLID_RULE = (
    "\n\nGiáo viên muốn bài hình khối khó hơn: giữ loại khối của câu và tăng số bước suy luận "
    "bằng kiến thức của bài (ghép thêm một khối, khoét bớt một phần, đổ nước/thả vật vào, nung "
    "chảy rồi đúc lại, hỏi tỉ lệ thể tích/diện tích cần sơn...). Đề nêu đủ số đo để vẽ và tính. "
    "KHÔNG đổi thành bài hình học phẳng."
)


def _stem_mismatch(stem: str, source: str) -> str | None:
    """Why the figure shows another solid than the stem describes (None when they agree)."""
    from app.services.stem_visual.templates.round_schematic import figure_stem_mismatch

    return figure_stem_mismatch(stem, source) or None


def _edit_scope_feedback(source: str, snapshot: QuestionEditSnapshot) -> str:
    from app.services.assignment_generation.curriculum import scope_feedback

    return scope_feedback(
        source, snapshot.grade, snapshot.chapter_name, snapshot.lesson_name
    )


def _figure_block(snapshot: QuestionEditSnapshot, prompt: str) -> str:
    """Figure context: the current construction, its role, and the construction grammar."""
    from app.services.assignment_generation.figures.catalog import FIGURE_FAMILIES

    guide = FIGURE_FAMILIES["plane_geometry"].guide
    solid = _solid_question(snapshot)
    if not snapshot.figure_source:
        if not (snapshot.has_figure or _asks_for_figure(prompt)):
            return ""
        if solid:
            return f"\n\n{_edit_scope_rule(snapshot)}{_SOLID_FIGURE_GUIDE}"
        return (
            f"\n\n{_edit_scope_rule(snapshot)}"
            "Nếu câu sau khi sửa cần hình (hình học phẳng), figureSource viết theo mẫu sau. "
            "Viết đề bằng chính các bước dựng có mẫu (mỗi bước dựng trong đề ứng với một câu của "
            "figureSource, mọi điểm trong đề đều được dựng):\n"
            f"{guide}"
        )
    if snapshot.visual_role == "data":
        role = (
            "Học sinh KHÔNG thấy đoạn dữ kiện này, chỉ thấy hình vẽ từ nó: đề tiếp tục yêu cầu đọc "
            "số liệu trên hình, không chép số liệu vào đề. Khi giáo viên đổi số liệu/tên điểm/cấu hình, "
            "sửa figureSource cho đúng; không đổi gì về hình thì trả lại nguyên figureSource."
        )
    else:
        role = (
            "Đề nêu đủ dữ kiện bằng lời, hình chỉ minh họa: figureSource phải khớp đúng các câu dựng "
            "và số liệu trong đề sau khi sửa."
        )
    return (
        f"\n\n{_edit_scope_rule(snapshot)}"
        f"Dữ kiện hình hiện tại (figureSource): {snapshot.figure_source}\n{role}\n"
        + (
            _SOLID_FIGURE_GUIDE
            if solid
            else f"Giữ cách viết từng câu dựng theo mẫu:\n{guide}"
        )
    )


def _build_user_prompt(
    command: QuestionEditRequested, document_notes: list[str] | None = None
) -> str:
    snapshot = command.snapshot.model_dump(
        mode="json",
        by_alias=True,
        exclude={"figure_source", "visual_role", "has_figure"},
    )
    notes = "\n\n".join(note.strip() for note in (document_notes or []) if note.strip())
    extra = f"\n\nTài liệu đính kèm (trích văn bản):\n{notes}" if notes else ""
    has_figure = (
        "\n\nCâu này hiện có hình minh họa do hệ thống dựng. Nếu chỉ sửa lời văn/câu hỏi thì hình "
        "được giữ; nếu đổi điểm, số đo hay bước dựng thì hình được dựng lại theo đề mới. Khi giáo viên "
        "yêu cầu bỏ hình mà dữ kiện đang nằm trên hình, viết đủ dữ kiện đó vào đề."
        if command.snapshot.has_figure or command.snapshot.figure_source
        else ""
    )
    return (
        f"Yêu cầu của giáo viên:\n{command.prompt.strip()}\n\n"
        "Câu hỏi hiện tại (JSON):\n"
        f"{json.dumps(snapshot, ensure_ascii=False, indent=2)}\n\n"
        "Trả về JSON câu đề xuất. Ảnh đính kèm (nếu có) là hình của câu này."
        f"{has_figure}{_figure_block(command.snapshot, command.prompt)}"
        f"{extra}"
    )
