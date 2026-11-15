"""Post-processing for assessment comments must stay faithful to nenOn."""

from app.schemas.student_assessment import StudentAssessmentCommentResult
from app.services.student_assessment_comment import (
    build_ly_do,
    enforce_error_comment,
    enforce_review_suggestions,
    normalize_trend_keys,
)


def _result(**kwargs) -> StudentAssessmentCommentResult:
    base = dict(
        mon="Toán",
        diemManh=[],
        canCaiThien=[],
        nhipLamBai=None,
        kieuSai=None,
        xuHuong=[],
        goiYOnTap=[],
        nhanXetChung="Nhận xét chung.",
    )
    base.update(kwargs)
    return StudentAssessmentCommentResult.model_validate(base)


def test_enforce_review_suggestions_replaces_invented_topics_and_generic_ly_do():
    result = _result(
        goiYOnTap=[
            {
                "uuTien": 1,
                "noiDung": "Ôn bất đẳng thức",
                "lyDo": "Kết quả chưa đạt yêu cầu, cần củng cố thêm kiến thức.",
                "goiY": "Làm thêm bài",
            },
            {
                "uuTien": 2,
                "noiDung": "Giải được phương trình tích và phương trình chứa ẩn ở mẫu cơ bản.",
                "lyDo": "Kết quả chưa đạt yêu cầu, cần củng cố thêm kiến thức.",
                "goiY": "Ôn điều kiện xác định.",
            },
        ]
    )
    nen_on = {
        "nenOn": [
            {
                "uuTien": 1,
                "noiDung": "Mô tả được ba vị trí tương đối của hai đường tròn.",
                "dung": 33.3,
                "soCau": 3,
                "nhan": "Cần cải thiện",
            },
            {
                "uuTien": 2,
                "noiDung": "Giải được phương trình tích và phương trình chứa ẩn ở mẫu cơ bản.",
                "dung": 0,
                "soCau": 3,
                "nhan": "Cần cải thiện",
            },
            {
                "uuTien": 3,
                "noiDung": "Tính được giá trị căn bậc hai, căn bậc ba bằng máy tính cầm tay.",
                "dung": 0,
                "soCau": 3,
                "nhan": "Cần cải thiện",
            },
        ]
    }

    fixed = enforce_review_suggestions(result, nen_on)
    assert len(fixed.goi_y_on_tap) == 3
    assert fixed.goi_y_on_tap[0].noi_dung.startswith("Mô tả được ba vị trí")
    assert "33.3%" in fixed.goi_y_on_tap[0].ly_do
    assert "3 câu" in fixed.goi_y_on_tap[0].ly_do
    assert fixed.goi_y_on_tap[1].goi_y == "Ôn điều kiện xác định."
    assert fixed.goi_y_on_tap[1].ly_do == "Chưa đạt điểm ở 3 câu khảo sát."
    assert "căn bậc hai" in fixed.goi_y_on_tap[2].noi_dung.casefold()
    assert "bất đẳng thức" not in " ".join(
        x.noi_dung.casefold() for x in fixed.goi_y_on_tap
    )


def test_build_ly_do_zero_and_partial():
    assert build_ly_do({"dung": 0, "soCau": 3}) == "Chưa đạt điểm ở 3 câu khảo sát."
    assert "33.3%" in build_ly_do({"dung": 33.3, "soCau": 3, "nhan": "Cần cải thiện"})


def test_normalize_trend_keys_rewrites_ability_wording_when_difficulty_not_comparable():
    result = _result(
        xuHuong=[
            {
                "key": "caMon",
                "nhan": None,
                "chenhLech": 12.5,
                "nhanXet": "Điểm của em đã có sự cải thiện so với trước.",
            },
            {
                "key": "chương3cănthức",
                "nhan": None,
                "chenhLech": 0,
                "nhanXet": "Kết quả ổn định.",
            },
        ]
    )
    assessment_input = {
        "chuong": [{"ten": "Chương 3: Căn thức"}],
        "xuHuong": {
            "mon": {
                "nhanDiem": "Tăng",
                "chenhLech": 12.5,
                "doKhoTuongDuong": False,
            },
            "Chương 3: Căn thức": {
                "nhanDiem": "Ổn định",
                "chenhLech": 0,
                "doKhoTuongDuong": True,
                "nhanNangLuc": "Ổn định",
            },
        },
    }

    fixed = normalize_trend_keys(result, assessment_input)
    assert fixed.xu_huong[0].key == "mon"
    assert fixed.xu_huong[0].nhan == "Tăng"
    assert "cải thiện" not in fixed.xu_huong[0].nhan_xet.casefold()
    assert "độ khó" in fixed.xu_huong[0].nhan_xet.casefold()
    assert fixed.xu_huong[1].key == "Chương 3: Căn thức"
    assert fixed.xu_huong[1].nhan == "Ổn định"


def test_enforce_error_comment_fills_evidence_when_no_step_grading():
    result = _result(
        kieuSai={
            "hayGap": None,
            "mucDoBangChung": None,
            "bangChung": None,
            "nhanXet": "Chưa đủ dữ liệu để xác định dạng lỗi.",
        }
    )
    assessment_input = {
        "kieuSai": {
            "daXacNhan": {"soBaiChamBuoc": 0, "hayGap": None},
            "chuaXacDinh": {"soBai": 10},
        }
    }
    fixed = enforce_error_comment(result, assessment_input)
    assert fixed.kieu_sai is not None
    assert fixed.kieu_sai.bang_chung == "0/10 bài được chấm bước."
    assert "chấm từng bước" in fixed.kieu_sai.nhan_xet.casefold()
