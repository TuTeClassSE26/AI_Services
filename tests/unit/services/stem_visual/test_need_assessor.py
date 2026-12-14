"""Unit tests for G0 & G2 Need Assessor."""

import pytest
from app.schemas.assignment_generation import QuestionKind, VerificationStatus
from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    Necessity,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.need_assessor import (
    DefaultNeedAssessor,
    references_provided_visual,
)


def make_snapshot(stem: str) -> FinalQuestionSnapshot:
    return FinalQuestionSnapshot(
        job_id="job_test_200",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="hash_200",
    )


def test_need_assessor_policy_off_no_figure():
    assessor = DefaultNeedAssessor()
    snap = make_snapshot("Giải phương trình x + 5 = 10.")
    res = assessor.assess_need(snap, policy=VisualPolicy.OFF)

    assert res.status == VisualStatus.NOT_REQUIRED
    assert res.is_required is False


def test_need_assessor_policy_off_with_explicit_figure_ref():
    assessor = DefaultNeedAssessor()
    snap = make_snapshot("Cho tam giác ABC như hình bên, tính độ dài cạnh BC.")
    res = assessor.assess_need(snap, policy=VisualPolicy.OFF)

    assert res.status == VisualStatus.DISABLED
    assert res.is_required is True
    assert res.necessity == Necessity.REQUIRED
    assert res.detail_code == "VISUAL_FEATURE_DISABLED"


def test_need_assessor_unsupported_3d_scope():
    assessor = DefaultNeedAssessor()
    snap = make_snapshot("Cho hình chóp S.ABCD có đáy là hình vuông cạnh a.")
    res = assessor.assess_need(snap, policy=VisualPolicy.AUTO)

    assert res.status == VisualStatus.NOT_REQUIRED
    assert res.is_required is False


def test_need_assessor_supported_2d_triangle():
    assessor = DefaultNeedAssessor()
    snap = make_snapshot(
        "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC."
    )
    res = assessor.assess_need(snap, policy=VisualPolicy.AUTO)

    assert res.status == VisualStatus.NOT_REQUIRED
    assert res.is_required is False
    assert res.necessity == Necessity.OPTIONAL

    res_req = assessor.assess_need(snap, policy=VisualPolicy.REQUIRED)
    assert res_req.status == VisualStatus.PENDING
    assert res_req.is_required is True
    assert res_req.necessity == Necessity.REQUIRED


def test_need_assessor_figure_dependency_triggers_auto_generation():
    assessor = DefaultNeedAssessor()
    snap = make_snapshot(
        "Dựa vào hình vẽ, cho tam giác ABC vuông tại A có AB = 3 cm, "
        "AC = 4 cm. Tính BC."
    )

    res = assessor.assess_need(snap, policy=VisualPolicy.AUTO)

    assert res.status == VisualStatus.PENDING
    assert res.necessity == Necessity.REQUIRED


def test_need_assessor_teacher_can_request_self_sufficient_figure():
    assessor = DefaultNeedAssessor()
    snap = make_snapshot(
        "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC."
    )

    assert (
        assessor.assess_need(snap, policy=VisualPolicy.AUTO).status
        == VisualStatus.NOT_REQUIRED
    )
    requested = assessor.assess_need(snap, policy=VisualPolicy.REQUIRED)
    assert requested.status == VisualStatus.PENDING
    assert requested.necessity == Necessity.REQUIRED


@pytest.mark.parametrize(
    "reference",
    [
        "Dựa trên sơ đồ sau,",
        "Căn cứ vào hình vẽ bên dưới,",
        "Quan sát hình và",
        "Nhìn vào hình minh họa,",
        "Theo hình số 1,",
        "Từ biểu đồ dưới đây,",
        "Các độ dài trong hình bên cho biết rằng",
        "Dữ kiện trên hình cho biết rằng",
        "Tam giác ABC được minh họa trong hình bên.",
        "Phễu được đặt vừa khít bên trong một ống trụ minh họa bên.",
        "Chiếc cốc như minh họa bên dưới có bán kính đáy 3 cm.",
    ],
)
def test_reference_detector_accepts_paraphrases(reference: str):
    assert references_provided_visual(reference)


@pytest.mark.parametrize(
    "stem",
    [
        "Cho hình tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC.",
        "Cho hình chóp S.ABCD có cạnh bên bằng a.",
        "Trong hình học, hãy tính diện tích tam giác ABC.",
        "Vẽ hình tam giác ABC và tính cạnh BC từ AB = 3 cm, AC = 4 cm.",
        "Giải phương trình và biểu diễn nghiệm bằng sơ đồ.",
        "Hình nón có bán kính đáy bên trong bằng 3 cm, minh họa cho bài toán thực tế.",
    ],
)
def test_reference_detector_does_not_treat_geometry_or_drawing_as_dependency(stem: str):
    assert not references_provided_visual(stem)


def test_need_assessor_unsupported_function_graph_and_variation_table():
    assessor = DefaultNeedAssessor()

    # DEC-01 / DEC-02: Bảng biến thiên / Đồ thị hàm số không được rơi vào NOT_REQUIRED khi AUTO
    snap_table = make_snapshot(
        "Cho hàm số y = f(x) có bảng biến thiên như sau. Tìm cực đại."
    )
    res_table = assessor.assess_need(snap_table, policy=VisualPolicy.AUTO)
    assert res_table.status == VisualStatus.UNSUPPORTED
    assert res_table.detail_code == "UNSUPPORTED_VISUAL_SCOPE"

    snap_graph = make_snapshot(
        "Đường cong trong hình vẽ bên là đồ thị của hàm số nào dưới đây?"
    )
    res_graph = assessor.assess_need(snap_graph, policy=VisualPolicy.AUTO)
    assert res_graph.status == VisualStatus.UNSUPPORTED
    assert res_graph.detail_code == "UNSUPPORTED_VISUAL_SCOPE"


def test_coordinate_motion_is_supported_when_both_endpoints_are_explicit():
    snap = make_snapshot(
        "Trên mặt phẳng tọa độ Oxy, máy bay đi từ M(-6;4) đến N(2;-2). "
        "Hãy vẽ quỹ đạo của máy bay."
    )
    res = DefaultNeedAssessor().assess_need(snap, policy=VisualPolicy.REQUIRED)
    assert res.status == VisualStatus.PENDING
