"""Write teacher-facing prose from backend-computed assessment numbers only."""

from __future__ import annotations

import json
import re
from typing import Any

from app.clients.openai_client import OpenAIClient
from app.schemas.student_assessment import (
    ErrorComment,
    ReviewSuggestion,
    StudentAssessmentCommentResult,
)

_SYSTEM = """Bạn viết nhận xét học tập cho giáo viên từ bảng số đã tính sẵn trong JSON input.

QUY TẮC DỮ LIỆU (bắt buộc):
1. Chỉ dùng các ô có trong JSON input. Không tính lại tỷ lệ. Không bịa số liệu.
2. Không nhắc nhóm có nhãn "Chưa đủ dữ liệu".
3. Không bịa nguyên nhân thái độ (chăm chỉ, lười, cố gắng, mất tập trung…).
4. Không suy diễn nguyên nhân kết quả thấp (thiếu kiến thức / tính toán kém / đọc đề sai…) nếu input không chứng minh.

điểm mạnh (diemManh):
- Chỉ nêu nội dung có nhãn tốt hơn các mục khác (thường là "Tốt" hoặc cao nhất trong chuong/tuDuy).
- Nếu nhãn chỉ là "Đạt một phần": nói là kết quả tương đối tốt hơn các nội dung khác, chưa khẳng định đã vững; nêu rõ cần củng cố.
- Không gọi là "điểm mạnh" tuyệt đối khi tỷ lệ còn thấp hoặc số câu ít.
- Không suy diễn mức độ hiểu biết khi chỉ có tỷ lệ trung bình trên ít câu.

cần cải thiện (canCaiThien):
- Luôn đưa các mức tư duy có nhãn "Cần cải thiện" (ưu tiên thongHieu, vanDung) nếu có trong tuDuy.
- Bổ sung 1–3 chương/kiến thức yếu có giá trị chẩn đoán cao; tổng khoảng 4–6 mục, tránh trùng lặp.
- bangChung phải là số liệu thực (ví dụ "13.6%" hoặc "13.6% trên 22 câu"), không viết chung chung.
- Không bịa nội dung ngoài input.

nhịp làm bài (nhipLamBai):
- Nếu nhipBaBaiGan lặp cùng một kieu: điền kieuLapLai = kieu đó, soBaiLapLai = số bài lặp.
- Chỉ mô tả tốc độ/điểm theo kieu; không suy nguyên nhân.

kiểu sai (kieuSai):
- Nếu daXacNhan.soBaiChamBuoc = 0 hoặc chưa có hayGap: hayGap=null.
- bangChung phải nêu số bài được chấm bước / tổng bài chưa xác định (ví dụ "0/10 bài được chấm bước.").
- nhanXet nói rõ chưa đủ dữ liệu chấm từng bước để xác định dạng lỗi thường gặp.
- Không viết theo hướng "học sinh không mắc lỗi".

xu hướng (xuHuong) — output là MẢNG:
- Mỗi mục: {key, nhan, chenhLech, nhanXet}.
- key = "mon" cho xu hướng toàn môn (input.xuHuong.mon); với chương dùng đúng tên chương từ input.chuong[].ten (không dùng slug).
- nhan = nhanDiem từ input (Tăng/Giảm/Ổn định). Không để null nếu có nhanDiem.
- Phân biệt rõ thay đổi ĐIỂM SỐ và thay đổi NĂNG LỰC.
- Khi doKhoTuongDuong=false hoặc thiếu nhanNangLuc: chỉ nói điểm tăng/giảm/ổn định; nhắc thêm rằng độ khó chưa tương đương nên chưa đánh giá được năng lực.
  CẤM các cụm: "đã tiến bộ", "có sự cải thiện", "năng lực tốt hơn", "năng lực tiến bộ", "học tập đã tiến bộ".
- Khi doKhoTuongDuong=true và có nhanNangLuc: mới được nhắc nhãn năng lực đó.

gợi ý ôn tập (goiYOnTap) — nghiêm ngặt:
- Phải tạo ĐÚNG số mục bằng độ dài nenOn, theo đúng thứ tự uuTien của nenOn.
- noiDung lấy từ nenOn[].noiDung (diễn đạt ngắn gọn được, không đổi ý).
- Không thêm, không bỏ, không gộp, không thay bằng nội dung ngoài nenOn.
- lyDo phải dùng số liệu của đúng mục (dung%, soCau). Mỗi mục một lyDo riêng; không dùng một câu chung cho mọi mục.
- Với dung=0: diễn đạt "Chưa đạt điểm ở N câu khảo sát"; không suy diễn em hoàn toàn không biết kiến thức đó.
- goiY là cách ôn cụ thể, xây dựng, không bịa kiến thức ngoài mục.

QUY TẮC VIẾT NHẬN XÉT CHUNG (nhanXetChung):
- Viết như lời nhận xét thực tế của giáo viên dành cho học sinh (có thể xưng "em").
- Không viết như báo cáo phân tích dữ liệu hoặc bản tổng hợp chỉ số thống kê.
- Không đưa phần trăm, số câu, điểm số hoặc tên biến kỹ thuật.
- Không lặp lại nguyên văn các nhận xét trong diemManh, canCaiThien, xuHuong, goiYOnTap.
- Phải khái quát tình hình học tập, khó khăn nổi bật (ví dụ thông hiểu/vận dụng yếu, chương/chủ đề yếu nổi bật trong input) và định hướng cải thiện cụ thể.
- Không dùng lời khuyên chung chung như "cố gắng hơn", "chăm chỉ hơn", "Hãy cố gắng…" nếu không có căn cứ.
- Không bịa thái độ, nguyên nhân hoặc sự tiến bộ năng lực khi điều kiện xu hướng không đảm bảo.
- Độ dài khoảng 80-120 từ.
- Tự kiểm tra: nếu đoạn có thể dùng nguyên văn cho hầu hết học sinh khác thì viết lại cụ thể hơn theo input.

Trả về đúng schema JSON đã yêu cầu, tiếng Việt."""


_ABILITY_PHRASES = re.compile(
    r"(tiến\s*bộ|cải\s*thiện|năng\s*lực\s*(tốt\s*hơn|tiến\s*bộ|đi\s*xuống)|"
    r"học\s*tập\s*đã\s*(tiến\s*bộ|cải\s*thiện)|có\s*sự\s*cải\s*thiện)",
    re.IGNORECASE,
)

_GENERIC_LY_DO = re.compile(
    r"(kết\s*quả\s*chưa\s*đạt\s*yêu\s*cầu|cần\s*củng\s*cố\s*thêm\s*kiến\s*thức|"
    r"nằm\s*trong\s*danh\s*sách\s*cần\s*ôn)",
    re.IGNORECASE,
)


def _nen_on_items(assessment_input: dict[str, Any]) -> list[dict[str, Any]]:
    raw = assessment_input.get("nenOn") or []
    items: list[dict[str, Any]] = []
    for index, item in enumerate(raw):
        if isinstance(item, dict):
            noi_dung = str(item.get("noiDung") or item.get("ten") or "").strip()
            if not noi_dung:
                continue
            items.append(
                {
                    "uuTien": int(item.get("uuTien") or index + 1),
                    "noiDung": noi_dung,
                    "dung": item.get("dung"),
                    "soCau": item.get("soCau"),
                    "nhan": item.get("nhan"),
                }
            )
            continue
        text = str(item).strip()
        if not text:
            continue
        # Legacy: "Tên kiến thức, 3 câu, Cần cải thiện"
        noi_dung = text.split(",")[0].strip() or text
        items.append(
            {
                "uuTien": index + 1,
                "noiDung": noi_dung,
                "dung": None,
                "soCau": None,
                "nhan": None,
            }
        )
    return items


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold().strip())


def _find_matching_suggestion(
    noi_dung: str,
    suggestions: list[ReviewSuggestion],
) -> ReviewSuggestion | None:
    target = _normalize(noi_dung)
    for suggestion in suggestions:
        candidate = _normalize(suggestion.noi_dung)
        if not candidate:
            continue
        if candidate == target or candidate in target or target in candidate:
            return suggestion
    return None


def _format_percent(value: Any) -> str | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number == int(number):
        return str(int(number))
    return f"{number:.1f}".rstrip("0").rstrip(".")


def build_ly_do(item: dict[str, Any]) -> str:
    """Deterministic evidence line from nenOn numbers."""
    dung = item.get("dung")
    so_cau = item.get("soCau")
    nhan = item.get("nhan")
    dung_text = _format_percent(dung)
    so_cau_text = None
    try:
        if so_cau is not None:
            so_cau_text = str(int(so_cau))
    except (TypeError, ValueError):
        so_cau_text = str(so_cau) if so_cau is not None else None

    if dung_text is not None and float(dung) == 0 and so_cau_text:
        return f"Chưa đạt điểm ở {so_cau_text} câu khảo sát."
    if dung_text is not None and so_cau_text:
        base = f"Kết quả đạt {dung_text}% trên {so_cau_text} câu."
        return f"{base} ({nhan})." if nhan else base
    if dung_text is not None:
        base = f"Kết quả đạt {dung_text}%."
        return f"{base} ({nhan})." if nhan else base
    if so_cau_text:
        return f"Có {so_cau_text} câu cần chú ý thêm."
    return "Nội dung này nằm trong danh sách cần ôn ưu tiên."


def _default_goi_y(noi_dung: str) -> str:
    return (
        f"Ôn lại kiến thức liên quan đến «{noi_dung}», "
        "làm thêm bài tập dạng tương tự và kiểm tra lại các bước giải."
    )


def _ly_do_needs_replace(ly_do: str, item: dict[str, Any]) -> bool:
    text = (ly_do or "").strip()
    if not text or _GENERIC_LY_DO.search(text):
        return True

    dung_text = _format_percent(item.get("dung"))
    if dung_text is not None:
        normalized = text.replace(",", ".")
        if dung_text not in normalized and dung_text.replace(".", ",") not in text:
            return True

    so_cau = item.get("soCau")
    if so_cau is not None:
        try:
            so_cau_text = str(int(float(so_cau)))
        except (TypeError, ValueError):
            so_cau_text = str(so_cau)
        if so_cau_text not in text:
            return True
    return False


def enforce_review_suggestions(
    result: StudentAssessmentCommentResult,
    assessment_input: dict[str, Any],
) -> StudentAssessmentCommentResult:
    """Force goiYOnTap to follow nenOn; overwrite generic lyDo with numeric evidence."""
    nen_on = _nen_on_items(assessment_input)
    if not nen_on:
        return result.model_copy(update={"goi_y_on_tap": []})

    existing = list(result.goi_y_on_tap)
    rebuilt: list[ReviewSuggestion] = []
    for item in nen_on:
        matched = _find_matching_suggestion(item["noiDung"], existing)
        ai_ly_do = matched.ly_do.strip() if matched and matched.ly_do else ""
        ly_do = (
            ai_ly_do if not _ly_do_needs_replace(ai_ly_do, item) else build_ly_do(item)
        )
        rebuilt.append(
            ReviewSuggestion(
                uuTien=item["uuTien"],
                noiDung=item["noiDung"],
                lyDo=ly_do,
                goiY=(
                    matched.goi_y.strip()
                    if matched and matched.goi_y.strip()
                    else _default_goi_y(item["noiDung"])
                ),
            )
        )
    return result.model_copy(update={"goi_y_on_tap": rebuilt})


def _trend_block(xu_huong_in: Any, key: str) -> dict[str, Any] | None:
    if not isinstance(xu_huong_in, dict):
        return None
    if key == "mon":
        block = xu_huong_in.get("mon") or xu_huong_in.get("caMon")
        return block if isinstance(block, dict) else None
    direct = xu_huong_in.get(key)
    if isinstance(direct, dict):
        return direct
    compact_key = re.sub(r"[^0-9a-zà-ỹ]+", "", key.casefold())
    for existing_key, value in xu_huong_in.items():
        existing_compact = re.sub(r"[^0-9a-zà-ỹ]+", "", str(existing_key).casefold())
        if (
            existing_compact
            and existing_compact == compact_key
            and isinstance(value, dict)
        ):
            return value
    return None


def _safe_score_trend_note(block: dict[str, Any], key: str) -> str:
    nhan = str(block.get("nhanDiem") or "").strip() or "Ổn định"
    delta = block.get("chenhLech")
    delta_text = _format_percent(delta)
    comparable = bool(block.get("doKhoTuongDuong"))
    scope = "toàn môn" if key == "mon" else f"«{key}»"

    if nhan == "Tăng":
        core = (
            f"Điểm số {scope} giai đoạn gần tăng"
            + (f" {delta_text} điểm phần trăm" if delta_text else "")
            + " so với giai đoạn trước."
        )
    elif nhan == "Giảm":
        core = (
            f"Điểm số {scope} giai đoạn gần giảm"
            + (f" {delta_text} điểm phần trăm" if delta_text else "")
            + " so với giai đoạn trước."
        )
    else:
        core = f"Điểm số {scope} duy trì ổn định so với giai đoạn trước."

    if not comparable:
        return (
            core
            + " Tuy nhiên, độ khó các bài chưa tương đương nên chưa thể đánh giá sự thay đổi về năng lực học tập."
        )
    ability = block.get("nhanNangLuc")
    if ability:
        return f"{core} Nhãn năng lực: {ability}."
    return core


def normalize_trend_keys(
    result: StudentAssessmentCommentResult,
    assessment_input: dict[str, Any],
) -> StudentAssessmentCommentResult:
    """Map legacy keys, fill nhan, rewrite unsafe ability wording when difficulty not comparable."""
    xu_huong_in = assessment_input.get("xuHuong") or {}
    chapter_names = [
        str(c.get("ten")).strip()
        for c in (assessment_input.get("chuong") or [])
        if isinstance(c, dict) and c.get("ten")
    ]

    def map_key(key: str) -> str:
        raw = (key or "").strip()
        lowered = raw.casefold()
        if lowered in {"mon", "camon", "cả môn", "ca mon"}:
            return "mon"
        for name in chapter_names:
            compact = re.sub(r"[^0-9a-zà-ỹ]+", "", name.casefold())
            if compact and compact == re.sub(r"[^0-9a-zà-ỹ]+", "", lowered):
                return name
        return raw

    updated = []
    for item in result.xu_huong:
        new_key = map_key(item.key)
        block = _trend_block(xu_huong_in, new_key)
        nhan = item.nhan
        if not nhan and isinstance(block, dict) and block.get("nhanDiem"):
            nhan = str(block["nhanDiem"])

        nhan_xet = item.nhan_xet
        if isinstance(block, dict):
            comparable = bool(block.get("doKhoTuongDuong"))
            empty = not (nhan_xet or "").strip()
            unsafe = bool(_ABILITY_PHRASES.search(nhan_xet or ""))
            if not comparable and (empty or unsafe):
                nhan_xet = _safe_score_trend_note(block, new_key)
            elif comparable and empty:
                nhan_xet = _safe_score_trend_note(block, new_key)

        updated.append(
            item.model_copy(
                update={
                    "key": new_key,
                    "nhan": nhan,
                    "nhan_xet": nhan_xet,
                    "chenh_lech": (
                        item.chenh_lech
                        if item.chenh_lech is not None
                        else (
                            block.get("chenhLech") if isinstance(block, dict) else None
                        )
                    ),
                }
            )
        )
    return result.model_copy(update={"xu_huong": updated})


def enforce_error_comment(
    result: StudentAssessmentCommentResult,
    assessment_input: dict[str, Any],
) -> StudentAssessmentCommentResult:
    """Fill bangChung/nhanXet when no step grading evidence exists."""
    kieu_sai_in = assessment_input.get("kieuSai") or {}
    da_xac_nhan = kieu_sai_in.get("daXacNhan") if isinstance(kieu_sai_in, dict) else {}
    chua_xac_dinh = (
        kieu_sai_in.get("chuaXacDinh") if isinstance(kieu_sai_in, dict) else {}
    )
    if not isinstance(da_xac_nhan, dict):
        return result

    so_cham_buoc = da_xac_nhan.get("soBaiChamBuoc")
    so_chua_xac_dinh = (
        chua_xac_dinh.get("soBai") if isinstance(chua_xac_dinh, dict) else None
    )
    hay_gap = da_xac_nhan.get("hayGap")

    try:
        so_cham_buoc_int = int(so_cham_buoc) if so_cham_buoc is not None else None
    except (TypeError, ValueError):
        so_cham_buoc_int = None

    if so_cham_buoc_int is None:
        return result

    current = result.kieu_sai or ErrorComment(nhanXet="")
    if so_cham_buoc_int > 0 and hay_gap:
        return result

    total = so_chua_xac_dinh if so_chua_xac_dinh is not None else so_cham_buoc_int
    bang_chung = f"{so_cham_buoc_int}/{total} bài được chấm bước."
    nhan_xet = (
        "Chưa có đủ dữ liệu chấm từng bước để xác định các dạng lỗi học sinh thường mắc phải."
        if so_cham_buoc_int == 0
        else current.nhan_xet
    )
    return result.model_copy(
        update={
            "kieu_sai": ErrorComment(
                hayGap=None if so_cham_buoc_int == 0 else current.hay_gap,
                mucDoBangChung=(
                    None if so_cham_buoc_int == 0 else current.muc_do_bang_chung
                ),
                bangChung=(
                    bang_chung
                    if so_cham_buoc_int == 0 or not current.bang_chung
                    else current.bang_chung
                ),
                nhanXet=nhan_xet or current.nhan_xet,
            )
        }
    )


async def generate_comment(
    assessment_input: dict[str, Any],
    client: OpenAIClient,
) -> StudentAssessmentCommentResult:
    """Turn backend assessment numbers into the structured Vietnamese comment."""

    raw = await client.create_structured_completion(
        messages=[
            {"role": "system", "content": _SYSTEM},
            {
                "role": "user",
                "content": json.dumps(assessment_input, ensure_ascii=False),
            },
        ],
        response_model=StudentAssessmentCommentResult,
    )
    raw = normalize_trend_keys(raw, assessment_input)
    raw = enforce_review_suggestions(raw, assessment_input)
    return enforce_error_comment(raw, assessment_input)
