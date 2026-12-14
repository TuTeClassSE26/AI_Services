"""A figure slot that cannot be drawn becomes a complete, flagged text item."""

import pytest
from app.schemas.assignment_generation import (
    Difficulty,
    GeneratedMcq,
    McqChoice,
    VerificationStatus,
    VisualRole,
)
from app.schemas.stem_visual import FinalQuestionSnapshot, VisualPolicy, VisualStatus
from app.services.assignment_generation.figure_first import (
    demote_figure_question_to_text,
    remove_figure_references,
)
from app.services.stem_visual.need_assessor import (
    DefaultNeedAssessor,
    asks_student_to_draw,
    references_provided_visual,
)

SOURCE = (
    "Cho đường tròn (O; 5 cm) và điểm A nằm ngoài đường tròn sao cho OA = 13 cm. "
    "Kẻ các tiếp tuyến AB, AC với (O) (B, C là các tiếp điểm)."
)


@pytest.mark.parametrize(
    "stem",
    [
        "Cho hình vẽ bên (độ dài tính theo cm). Tính độ dài AB.",
        "Cho hình vẽ bên, trong đó AB, AC là các tiếp tuyến. Tính AB.",
        "Dựa vào hình vẽ, tính độ dài AB.",
        "Cho đồ thị hàm số y = f(x) như hình bên. Hàm số đồng biến trên khoảng nào?",
        "Quan sát bảng biến thiên ở hình dưới đây, tìm cực đại của hàm số.",
        "Trong hình vẽ bên, tứ giác ABOC nội tiếp. Tính góc BOC.",
    ],
)
def test_figure_references_are_removed(stem: str) -> None:
    cleaned = remove_figure_references(stem)
    assert not references_provided_visual(cleaned)
    assert cleaned[0].isupper()


def test_shape_names_are_not_figure_references() -> None:
    assert (
        remove_figure_references("Cho hình vuông ABCD. Tính AC.")
        == "Cho hình vuông ABCD. Tính AC."
    )


def test_demoted_question_states_the_figure_data_and_drops_the_figure() -> None:
    question = GeneratedMcq(
        sequence=1,
        stem="Cho hình vẽ bên (độ dài tính theo cm). Tính độ dài AB.",
        choices=[
            McqChoice(label=label, content=value)
            for label, value in zip("ABCD", "12 10 13 11".split(), strict=True)
        ],
        correct_labels=["A"],
        difficulty=Difficulty.HARD,
        score=1,
        verification_status=VerificationStatus.PASSED,
        visual_role=VisualRole.DATA,
        figure_source=SOURCE,
    )
    demoted = demote_figure_question_to_text(question, SOURCE)
    assert demoted.stem.startswith(SOURCE)
    assert "hình vẽ" not in demoted.stem
    assert demoted.visual_role == VisualRole.NONE
    assert demoted.figure_source is None
    demoted.reject_reasons.append("figure_not_drawn")
    assert question.reject_reasons == []


@pytest.mark.parametrize(
    ("stem", "expected"),
    [
        ("Vẽ đồ thị hàm số y = x^2.", True),
        (
            "Cho hàm số y = x² - 2x + 1 có đồ thị (P). a) Vẽ (P). b) Tìm giao điểm.",
            True,
        ),
        ("Biểu diễn tập hợp [-2; 3) trên trục số.", True),
        ("Lập bảng biến thiên của hàm số y = x^3 - 3x.", True),
        ("Cho đồ thị hàm số như hình vẽ. Hàm số đồng biến trên khoảng nào?", False),
        ("Hình vẽ bên biểu diễn miền nghiệm của bất phương trình nào?", False),
        ("Cho tam giác ABC. Vẽ đường cao AH. Tính AH.", False),
        ("Vẽ đường tròn (O) đường kính AB. Lấy C thuộc (O).", False),
    ],
)
def test_draw_tasks_are_recognised(stem: str, expected: bool) -> None:
    assert asks_student_to_draw(stem) is expected


def test_graph_the_student_must_draw_gets_no_automatic_figure() -> None:
    snapshot = FinalQuestionSnapshot(
        job_id="job",
        sequence=1,
        question_type="essay",
        stem="Cho hàm số y = x^2 - 4x + 3. a) Vẽ đồ thị (P) của hàm số. b) Tìm m để d cắt (P).",
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="hash",
    )
    result = DefaultNeedAssessor().assess_need(snapshot, policy=VisualPolicy.AUTO)
    assert result.status == VisualStatus.NOT_REQUIRED
    assert result.detail_code == "VISUAL_IS_ANSWER"


# --- Step 2: figure quality gates -------------------------------------------------
from app.services.assignment_generation.figure_checks import (  # noqa: E402
    asked_quantity,
    figure_value,
)
from app.services.assignment_generation.figures.complexity import (  # noqa: E402
    figure_quality_feedback,
)
from app.services.stem_visual.templates.plane_construction import (  # noqa: E402
    layout_plane_figure,
    parse_plane_construction_evidence,
    proved_right_angles,
)

_TANGENTS = (
    "Cho đường tròn (O; 5 cm). Lấy điểm A nằm ngoài (O) sao cho OA = 13 cm. "
    "Kẻ các tiếp tuyến AB, AC với (O) (B, C là các tiếp điểm). Gọi H là giao điểm của OA và BC."
)


def test_hard_item_needs_a_rich_figure() -> None:
    simple = "Cho tam giác ABC vuông tại A có AB = 6 cm, AC = 8 cm. Kẻ đường cao AH của tam giác ABC."
    assert "chưa đủ độ khó" in figure_quality_feedback(simple, Difficulty.HARD)
    assert figure_quality_feedback(simple, Difficulty.EASY) == ""
    assert figure_quality_feedback(_TANGENTS, Difficulty.HARD) == ""


def test_the_asked_length_or_angle_is_measured_on_the_figure() -> None:
    length = asked_quantity(
        "Cho hình vẽ bên. a) Chứng minh ABOC nội tiếp. b) Tính độ dài AB."
    )
    assert length is not None and round(figure_value(_TANGENTS, length) or 0, 6) == 12
    angle = asked_quantity("Tính số đo góc AOB.")
    assert angle is not None and angle.points == ("A", "O", "B")
    assert asked_quantity("Tính tỉ số AH/AB.") is None
    assert asked_quantity("Chứng minh AB = AC.") is None
    asked = asked_quantity("Tam giác ABC vuông tại A, kẻ đường cao AH. Hỏi độ dài AH?")
    assert asked is not None and asked.points == ("A", "H")
    altitude = asked_quantity("Tam giác ABC vuông tại A. Tính độ dài đường cao AH.")
    assert altitude is not None and altitude.points == ("A", "H")
    assert asked_quantity("Tính độ dài đường trung tuyến AM.") is not None


def test_right_angles_to_be_proved_are_not_marked_on_the_figure() -> None:
    statements = parse_plane_construction_evidence(_TANGENTS).statements
    claims = proved_right_angles(
        "a) Chứng minh góc ABO = 90°. b) Kẻ AH vuông góc với BC."
    )
    assert claims == ("angle:A,B,O",)
    assert ("B", "O", "A") in layout_plane_figure(statements).right_markers
    hidden = layout_plane_figure(statements, hidden_claims=claims).right_markers
    assert ("B", "O", "A") not in hidden and ("C", "O", "A") in hidden
