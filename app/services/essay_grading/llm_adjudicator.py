"""LLM Adjudicator for evaluating complex mathematical and logical transformations.

Uses provider-agnostic LLMClient Protocol (app.clients.base_llm.LLMClient)
to verify student steps against reference checkpoints, detecting calculation
errors, logic gaps, and carry-over/consequential errors.
"""

import json
import logging
from typing import Any
from pydantic import BaseModel, Field

from app.clients.base_llm import LLMClient
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.common import APIModel
from app.schemas.essay_grading import (
    ExtractedStudentStep,
    StepEvaluation,
    StepEvaluationStatus,
    VerifierType,
)

logger = logging.getLogger(__name__)


class LLMStepDecision(APIModel):
    """Structured decision for one reference checkpoint returned by LLM."""

    checkpoint_step_order: int = Field(
        ...,
        description="Số thứ tự mốc barem (1-indexed, khớp chính xác với step_order trong barem)",
    )
    status: StepEvaluationStatus = Field(
        ...,
        description="Trạng thái đánh giá: CORRECT, CALCULATION_ERROR, LOGIC_ERROR, CONSEQUENTIAL_ERROR, SKIPPED",
    )
    is_first_meaningful_error: bool = Field(
        False,
        description="Đánh dấu nếu đây là mốc đầu tiên học sinh làm sai bản chất hoặc tính toán sai",
    )
    consequential_error: bool = Field(
        False,
        description="Đánh dấu nếu mốc này sai do dùng kết quả sai từ mốc trước đó nhưng phương pháp/công thức vẫn đúng",
    )
    student_evidence: str | None = Field(
        None,
        description="Đoạn văn/biểu thức trích từ bài làm chứng minh cho mốc này (hoặc null nếu học sinh bỏ sót)",
    )
    feedback: str = Field(
        ...,
        description="Lời nhận xét sư phạm chi tiết giải thích rõ đúng/sai/thiếu và vì sao",
    )
    confidence: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Độ tự tin của AI vào đánh giá này (0.0 - 1.0)",
    )


class LLMAdjudicationResponse(APIModel):
    """Complete structured response from LLM Adjudicator."""

    decisions: list[LLMStepDecision] = Field(
        default_factory=list,
        description="Danh sách đánh giá cho TẤT CẢ các mốc trong Barem (từ mốc 1 đến mốc N)",
    )
    overall_method_matched: bool = Field(
        True,
        description="Học sinh có đi đúng hướng theo phương pháp này không",
    )
    reasoning_summary: str = Field(
        ...,
        description="Tóm tắt tổng quan về ưu/nhược điểm trong chuỗi lập luận của học sinh",
    )


class LLMAdjudicator:
    """Provider-agnostic adjudicator for advanced mathematical step evaluation."""

    def __init__(self, llm_client: LLMClient) -> None:
        self._llm = llm_client

    def _build_prompt(
        self,
        raw_problem: str,
        method: SolutionMethod,
        student_steps: list[ExtractedStudentStep],
    ) -> list[dict[str, str]]:
        """Construct pedagogical system and user messages for structured completion."""
        system_prompt = (
            "Bạn là một Chuyên gia Giám khảo Chấm thi Tự luận môn Khoa học Tự nhiên (Toán, Lý, Hóa) cấp THPT theo chuẩn Sư phạm Quốc gia.\n"
            "Nhiệm vụ của bạn là duyệt qua TẤT CẢ các mốc trong Barem chuẩn (Checkpoints) và đối chiếu với TOÀN BỘ bài làm của học sinh.\n\n"
            "QUY TẮC ĐÁNH GIÁ SƯ PHẠM BẮT BUỘC:\n"
            "1. ĐỐI CHIẾU TỪNG MỐC BAREM (từ mốc 1 đến mốc cuối cùng):\n"
            "   - 'CORRECT': Học sinh có làm mốc này và kết quả toán học/lập luận chính xác. CHẤP NHẬN MỌI CÁCH VIẾT TƯƠNG ĐƯƠNG ĐẠI SỐ / TỔ HỢP / PHÂN SỐ (ví dụ: \\binom{n}{k} ≡ C_n^k ≡ C(n,k), phép nhân · ≡ * ≡ ×, phân số chưa rút gọn 10/45 ≡ 2/9, 6/45 ≡ 2/15, 12/45 ≡ 4/15, 11/45 ≡ (8+3)/45, số thập phân 0,88 = 0.88). Học sinh viết phân số chưa rút gọn hoặc viết dạng biểu thức phép tính đều HOÀN TOÀN ĐÚNG và BẮT BUỘC đặt status='CORRECT'. TUYỆT ĐỐI KHÔNG trừ điểm hay đánh giá sai chỉ vì phân số chưa rút gọn tối giản.\n"
            "   - 'CALCULATION_ERROR': Học sinh có làm mốc này nhưng tính toán sai số, quên số hạng, hoặc nhầm lẫn số học ĐỘC LẬP tại chính mốc này (ra một con số thực sự SAI KHÁC với kết quả đúng của mốc). TUYỆT ĐỐI KHÔNG gán CALCULATION_ERROR nếu kết quả của học sinh và Barem rút gọn ra CÙNG MỘT GIÁ TRỊ TOÁN HỌC.\n"
            "   - 'LOGIC_ERROR': Học sinh áp dụng sai bản chất công thức hoặc suy luận sai logic toán học.\n"
            "   - 'CONSEQUENTIAL_ERROR' (LỖI DÂY CHUYỀN): Mốc này học sinh dùng ĐÚNG công thức/phương pháp nhưng thay kết quả sai từ mốc trước sang (Ví dụ: mốc 4 học sinh tính sai E(X)=2,0; mốc 5 học sinh áp dụng đúng công thức V(X) = 5,01 - [E(X)]^2 = 5,01 - 2,0^2 = 1,01; mốc 6 lấy căn bậc hai sigma(X) = sqrt(1,01) ≈ 1,005). Khi đó mốc 5 và 6 BẮT BUỘC đặt status='CONSEQUENTIAL_ERROR' và consequential_error=True (TUYỆT ĐỐI KHÔNG gán 'CALCULATION_ERROR' chỉ vì kết quả cuối không khớp với Barem chuẩn khi mà công thức của học sinh hoàn toàn hợp lệ theo số liệu sai của bước trước). Nhận xét rõ: 'Học sinh áp dụng đúng công thức theo kết quả của mốc trước'.\n"
            "   - 'SKIPPED': Đề bài/Barem có yêu cầu mốc này nhưng trong toàn bộ bài làm học sinh HOÀN TOÀN KHÔNG CÓ bước thực hiện này (Ví dụ: đề yêu cầu tính độ lệch chuẩn nhưng bài làm không có bất kỳ dòng nào tính độ lệch chuẩn). Khi đó BẮT BUỘC đặt status='SKIPPED', student_evidence=null, feedback='Học sinh bỏ sót không tính... theo yêu cầu đề bài.'. TUYỆT ĐỐI KHÔNG tự bịa ra bằng chứng evidence khi bài làm không có.\n"
            "2. XÁC ĐỊNH LỖI ĐẦU TIÊN (is_first_meaningful_error):\n"
            "   - Đánh dấu is_first_meaningful_error=True DUY NHẤT cho mốc ĐẦU TIÊN mà học sinh bị sai (CALCULATION_ERROR, LOGIC_ERROR) hoặc bị thiếu (SKIPPED). Các mốc sau đó BẮT BUỘC đặt is_first_meaningful_error=False.\n"
            "3. FEEDBACK SƯ PHẠM:\n"
            "   - Ngắn gọn, chuẩn xác, mang tính xây dựng sư phạm.\n"
            "   - Nếu mốc làm đúng: Nhận xét ngắn gọn học sinh đã làm đúng mốc nào.\n"
            "   - Nếu mốc là lỗi dây chuyền: Nêu rõ công thức bước này đúng theo số liệu sai trước đó.\n"
            "   - Nếu mốc làm sai hoặc thiếu: Nêu rõ học sinh nhầm lẫn hoặc bỏ sót điều gì và kết quả đúng là bao nhiêu.\n"
            "4. ĐẦY ĐỦ: BẮT BUỘC trả về đúng số lượng decisions tương ứng với tất cả các mốc trong Barem (checkpoint_step_order từ 1 đến N)."
        )

        checkpoints_text = "\n".join(
            [
                f"- Mốc {cp.step_order} [{cp.name}]: Kỳ vọng đạt được -> {cp.expected_outcome} (Bắt buộc: {cp.is_mandatory})"
                for cp in method.checkpoints
            ]
        )

        student_work_text = "\n".join(
            [
                f"[Dòng {s.step_index}] {s.raw_text}"
                for s in student_steps
            ]
        )

        user_prompt = (
            f"### ĐỀ BÀI GỐC:\n{raw_problem}\n\n"
            f"### BAREM CHUẨN - CÁC MỐC CẦN ĐẠT ({method.method_name}):\n{checkpoints_text}\n\n"
            f"### TOÀN BỘ BÀI LÀM CỦA HỌC SINH:\n{student_work_text}\n\n"
            "Hãy đối chiếu bài làm của học sinh với từng mốc trong Barem trên và đưa ra đánh giá cho tất cả các mốc."
        )

        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    async def adjudicate(
        self,
        raw_problem: str,
        method: SolutionMethod,
        student_steps: list[ExtractedStudentStep],
    ) -> LLMAdjudicationResponse:
        """Evaluate student steps against reference method using LLM structured completion."""
        messages = self._build_prompt(raw_problem, method, student_steps)
        logger.info(
            "Invoking LLM Adjudicator for method=%s (%d checkpoints, %d student lines)",
            method.method_id,
            len(method.checkpoints),
            len(student_steps),
        )

        response = await self._llm.create_structured_completion(
            messages=messages,
            response_model=LLMAdjudicationResponse,
            temperature=0.0,
        )
        return response
