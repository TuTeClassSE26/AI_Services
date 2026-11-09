"""Few-shot style exemplars for student insights (scope-scoped, not copied verbatim)."""

from __future__ import annotations

from app.schemas.student_insight import AIInsightScope

_FEWSHOT_USAGE_RULES = """
QUY TẮC SỬ DỤNG VÍ DỤ:
- Các ví dụ chỉ dùng để học văn phong, cách triển khai ý và mức độ chi tiết.
- Không sao chép nguyên văn câu chữ trong ví dụ.
- Không mặc định mọi học sinh cùng một label có cùng biểu hiện năng lực.
- Phải căn cứ vào evidence/assessments của học sinh hiện tại để lựa chọn nội dung nhận xét.
- Có thể thay đổi cấu trúc câu để tránh lặp lại giữa các nhận xét.
- Không sử dụng thông tin trong ví dụ làm bằng chứng cho học sinh hiện tại.

QUY TẮC ƯU TIÊN BẰNG CHỨNG:
1. Evidence thực tế của học sinh luôn có độ ưu tiên cao nhất.
2. Ví dụ tham khảo chỉ cung cấp phong cách diễn đạt, không cung cấp biểu hiện năng lực cho học sinh hiện tại.
3. Chỉ được mô tả thao tác, biểu hiện hoặc khó khăn cụ thể nếu evidence/summary/limitations thực tế xác nhận.
4. Nếu evidence chỉ có kết quả đánh giá tổng hợp (label + achievementRate + questionCount), chỉ nhận xét ở cấp độ tổng quát tương ứng — CẤM bịa “chọn phương pháp”, “triển khai bước giải”, “kết hợp kiến thức” khi input không nói.
5. Không lấy biểu hiện trong ví dụ tham khảo để điền thông tin còn thiếu trong input.
6. Không biến achievementRate thấp thành kết luận về một thao tác giải toán cụ thể.
7. CẤM lời khuyên chung cuối đoạn (“cần luyện tập”, “tiếp tục rèn…”).
""".strip()

# Exemplars lean general when evidence is aggregate-only; specific verbs only when data says so.
_COGNITIVE_FEWSHOTS: tuple[str, ...] = (
    """
Mẫu C1 — Điểm mạnh: Nhận biết (GOOD), evidence có mô tả biểu hiện
Tình huống: Đánh giá mức tư duy Nhận biết.
Dữ liệu: label=GOOD; evidence summary mô tả em nhận diện đúng dạng quen và xác định thành phần cơ bản.
Nhận xét mẫu: Em nhận diện tốt các dạng đã học. Với bài quen thuộc, em xác định được dạng bài và các thành phần cần thiết để chọn hướng giải phù hợp.
""".strip(),
    """
Mẫu C2 — Điểm mạnh: Thông hiểu (GOOD), evidence có mô tả biểu hiện
Tình huống: Đánh giá mức tư duy Thông hiểu.
Dữ liệu: label=GOOD; evidence cho thấy em giải thích được mối liên hệ giữa giả thiết và kết luận ở bài quen.
Nhận xét mẫu: Em giải thích khá rõ các bước và mối liên hệ trong bài toán thông hiểu. Khi cần làm rõ vì sao chọn một phép biến đổi, em nêu được ý chính theo đúng bản chất kiến thức đã học.
""".strip(),
    """
Mẫu C3 — Điểm yếu: Vận dụng (NEEDS_IMPROVEMENT), evidence chỉ tổng hợp
Tình huống: Đánh giá mức tư duy Vận dụng.
Dữ liệu: label=NEEDS_IMPROVEMENT; evidence chỉ có achievementRate/questionCount, summary="Vận dụng" — KHÔNG có mô tả thao tác.
Nhận xét mẫu: Khả năng vận dụng kiến thức vào giải quyết các bài toán của em còn hạn chế. Qua các bài đánh giá, kết quả ở nhóm yêu cầu vận dụng chưa đáp ứng tốt yêu cầu của mức tư duy này.
""".strip(),
    """
Mẫu C4 — Điểm yếu: Thông hiểu (NEEDS_IMPROVEMENT), evidence chỉ tổng hợp
Tình huống: Đánh giá mức tư duy Thông hiểu.
Dữ liệu: label=NEEDS_IMPROVEMENT; evidence tổng hợp, không mô tả thao tác giải thích cụ thể.
Nhận xét mẫu: Ở mức thông hiểu, kết quả của em còn hạn chế so với yêu cầu. Em chưa đáp ứng ổn định yêu cầu của mức tư duy này trên các bài đã đánh giá.
""".strip(),
    """
Mẫu C5 — Điểm yếu: Nhận biết (NEEDS_IMPROVEMENT), evidence chỉ tổng hợp
Tình huống: Đánh giá mức tư duy Nhận biết.
Dữ liệu: label=NEEDS_IMPROVEMENT; evidence tổng hợp.
Nhận xét mẫu: Khả năng nhận biết của em còn hạn chế trên các bài đã đánh giá. Em chưa đạt yêu cầu ổn định ở mức tư duy này.
""".strip(),
    """
Mẫu C6 — Đạt một phần: Vận dụng (PARTIAL), evidence tổng hợp
Tình huống: Đánh giá mức tư duy Vận dụng.
Dữ liệu: label=PARTIAL; evidence tổng hợp.
Nhận xét mẫu: Em đã đạt một phần yêu cầu ở mức vận dụng. Kết quả chưa đều giữa các bài thuộc nhóm này.
""".strip(),
    """
Mẫu C7 — Đạt một phần: Thông hiểu (PARTIAL), evidence tổng hợp
Tình huống: Đánh giá mức tư duy Thông hiểu.
Dữ liệu: label=PARTIAL; evidence tổng hợp.
Nhận xét mẫu: Em nắm được một phần yêu cầu thông hiểu trên các bài đã đánh giá. Mức thể hiện còn chưa đều.
""".strip(),
    """
Mẫu C8 — Tương đối: nhận biết đỡ hơn khi cả ba mức đều yếu
Tình huống: So sánh tương đối; cả ba mức NEEDS_IMPROVEMENT; có cognitiveProfile.
Dữ liệu: relativeStrongest=Nhận biết; relativeWeakest=Thông hiểu/Vận dụng.
Nhận xét mẫu: Em đạt kết quả ở mức nhận biết tốt hơn một chút so với các mức còn lại. Em vẫn còn hạn chế ở mức thông hiểu và vận dụng trên các bài đã đánh giá.
""".strip(),
    """
Mẫu C9 — Điểm mạnh vận dụng khi evidence có mô tả biểu hiện
Tình huống: Đánh giá mức Vận dụng; các mức khác cũng GOOD.
Dữ liệu: label=GOOD; evidence summary nêu em chọn được phương pháp phù hợp.
Nhận xét mẫu: Em vận dụng kiến thức khá vững khi bài đòi hỏi chọn và phối hợp phương pháp. Ở các tình huống quen và bán quen, em đi đúng hướng giải.
""".strip(),
    """
Mẫu C10 — Thận trọng khi evidence hạn chế
Tình huống: limitation LIMITED_EVIDENCE.
Dữ liệu: label=NEEDS_IMPROVEMENT; limitations gồm LIMITED_EVIDENCE.
Nhận xét mẫu: Trên các bài đánh giá gần đây, kết quả ở mức vận dụng của em còn hạn chế. Cần thêm dữ liệu ở nhiều bài hơn để khẳng định mức độ ổn định của hạn chế này.
""".strip(),
    """
Mẫu C11 — Không nâng giọng khi chỉ PARTIAL
Tình huống: Đánh giá mức Nhận biết đạt một phần.
Dữ liệu: label=PARTIAL; không viết như đã vững hoàn toàn.
Nhận xét mẫu: Em đạt một phần yêu cầu nhận biết trên các bài đã đánh giá. Kết quả ở mức này chưa đều.
""".strip(),
    """
Mẫu C12 — Không phán xét thái độ; evidence tổng hợp
Tình huống: Đánh giá mức Vận dụng yếu; cấm suy thái độ.
Dữ liệu: label=NEEDS_IMPROVEMENT; forbiddenClaims có CAUSAL_COGNITIVE; evidence tổng hợp.
Nhận xét mẫu: Em còn hạn chế khi phải vận dụng kiến thức vào các bài toán thuộc mức này. Kết quả trên các bài đánh giá chưa đáp ứng tốt yêu cầu vận dụng.
""".strip(),
)

_FEWSHOTS_BY_SCOPE: dict[AIInsightScope, tuple[str, ...]] = {
    AIInsightScope.COGNITIVE: _COGNITIVE_FEWSHOTS,
}


def build_fewshot_block(scope: AIInsightScope) -> str | None:
    """Return scope-specific few-shot block, or None when no exemplars are registered."""
    examples = _FEWSHOTS_BY_SCOPE.get(scope)
    if not examples:
        return None
    body = "\n\n".join(examples)
    return f"{_FEWSHOT_USAGE_RULES}\n\nVÍ DỤ THAM KHẢO (scope {scope.value}):\n\n{body}"
