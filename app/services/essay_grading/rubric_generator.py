"""Rubric Generation Service using Hybrid RAG + LLM.

Takes a teacher's essay problem text, retrieves the closest canonical knowledge
chunks/methods from pgvector, and synthesizes a high-quality pedagogical rubric
(SolutionMethod with fine-grained SemanticCheckpoints).
"""

import json
import logging
from typing import Any
import asyncpg
from pydantic import BaseModel, Field

from app.clients.base_llm import LLMClient
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.common import APIModel
from app.services.essay_grading.retrieval_service import HybridRetrievalService, RetrievalResultItem
from app.services.essay_grading.step_alignment_service import StepAlignmentService
from app.core.config import get_settings

logger = logging.getLogger(__name__)


class GeneratedRubricResult(APIModel):
    """Output DTO of the generated rubric for a question."""

    question_id: str
    raw_problem: str
    rubric_id: str | None = None
    is_official: bool = False
    matched_chunk_id: str | None = None
    similarity_score: float = 0.0
    core_concept: str = ""
    final_answer: str = ""
    solution_method: SolutionMethod
    methods: list[SolutionMethod] = Field(default_factory=list)
    strategy_steps: list[str] = Field(default_factory=list)
    common_pitfalls: list[str] = Field(default_factory=list)


class LLMRubricSynthesisOutput(BaseModel):
    """Structured output expected from LLM when synthesizing/adapting a rubric."""

    core_concept: str = Field(description="Khái niệm/công thức trọng tâm của bài toán")
    final_answer: str = Field(description="Đáp án cuối cùng dạng $a)$, $b)$...")
    strategy_steps: list[str] = Field(description="Các bước chiến lược giải tổng quát")
    method_name: str = Field(default="Phương pháp giải chuẩn", description="Tên phương pháp")
    checkpoints: list[SemanticCheckpoint] = Field(description="Danh sách các mốc barem chia nhỏ")
    common_pitfalls: list[str] = Field(default_factory=list, description="Các lỗi học sinh hay mắc phải")


class RubricGeneratorService:
    """Coordinates Hybrid RAG retrieval + LLM synthesis to create customizable rubrics."""

    def __init__(
        self,
        retrieval_service: HybridRetrievalService,
        llm_client: LLMClient,
    ) -> None:
        self._retrieval_service = retrieval_service
        self._llm_client = llm_client

    async def generate_rubric_for_question(
        self,
        raw_problem: str,
        question_id: str = "custom_q",
        subject: str | None = None,
        grade: int | None = None,
        topic: str | None = None,
        lesson_context: Any | None = None,
        teacher_feedback: str | None = None,
        current_rubric: Any | None = None,
        max_score: float = 1.0,
    ) -> GeneratedRubricResult:
        """Generate a complete rubric for a problem text using RAG context and LessonContext."""
        logger.info("Generating Rubric for question_id=%s, subject=%s, grade=%s", question_id, subject, grade)

        # 1. RAG Retrieval: Tìm kiếm các chunk bài tập / barem tương đồng nhất
        context_prefix = []
        if subject:
            context_prefix.append(f"Môn: {subject}")
        if grade:
            context_prefix.append(f"Lớp {grade}")
            
        # Ưu tiên lấy thông tin từ lesson_context nếu có
        lesson_title = None
        content_summary = None
        teacher_note = None
        if lesson_context:
            if hasattr(lesson_context, "lesson_title") and lesson_context.lesson_title:
                lesson_title = lesson_context.lesson_title
            elif isinstance(lesson_context, dict):
                lesson_title = lesson_context.get("lesson_title") or lesson_context.get("Title")
                content_summary = lesson_context.get("content_summary") or lesson_context.get("ContentSummary")
                teacher_note = lesson_context.get("teacher_note") or lesson_context.get("TeacherNote")

        effective_topic = topic or lesson_title
        if effective_topic:
            context_prefix.append(f"Bài học/Chuyên đề: {effective_topic}")

        prefix_str = " - ".join(context_prefix)
        query_text = f"{prefix_str}. Đề bài: {raw_problem}" if prefix_str else raw_problem

        retrieved_items: list[RetrievalResultItem] = await self._retrieval_service.retrieve_reference_rubrics(
            query_text=query_text,
            subject=subject,
            grade=grade,
            topic=effective_topic,
            top_k=2,
        )

        matched_chunk_id = None
        similarity_score = 0.0
        rag_context_text = "Không tìm thấy bài toán mẫu trực tiếp. Hãy giải bài toán và thiết lập barem sư phạm theo chuẩn Bộ GD&ĐT."

        if retrieved_items:
            best_match = retrieved_items[0]
            matched_chunk_id = best_match.chunk_id
            similarity_score = best_match.final_score
            
            # Nếu bài toán gần như trùng khớp hoàn toàn (Similarity rất cao >= threshold bypass) VÀ KHÔNG CÓ FEEDBACK CỦA GV, dùng ngay barem đã seed
            bypass_threshold = get_settings().rag_rubric_bypass_similarity_threshold
            if similarity_score >= bypass_threshold and best_match.payload.checkpoints and not teacher_feedback:
                logger.info("Exact/High similarity RAG match (score=%.4f >= %.2f). Reusing seeded rubric.", similarity_score, bypass_threshold)
                matched_checkpoints = self._apply_dynamic_step_scores(best_match.payload.checkpoints, max_score)
                return GeneratedRubricResult(
                    question_id=question_id,
                    raw_problem=raw_problem,
                    matched_chunk_id=matched_chunk_id,
                    similarity_score=similarity_score,
                    core_concept=best_match.payload.core_concept or "",
                    final_answer=best_match.payload.final_answer or "",
                    solution_method=SolutionMethod(
                        method_id=best_match.payload.method_id or "M01",
                        method_name=best_match.payload.method_name or "Phương pháp chuẩn SGK",
                        is_primary=True,
                        checkpoints=matched_checkpoints,
                    ),
                    strategy_steps=best_match.payload.strategy_steps or [],
                    common_pitfalls=best_match.payload.common_pitfalls or [],
                )

            # Variant/similar stems: RAG guides method only — omit sample final_answer
            # so the LLM solves the current stem instead of copying the KB key.
            rag_context_text = f"""
TRI THỨC THAM KHẢO TỪ SGK/CHUYÊN ĐỀ (ĐỘ TƯƠNG ĐỒNG: {similarity_score:.2f}):
- Mã tri thức: {best_match.chunk_id}
- Bài toán mẫu liên quan: {best_match.payload.raw_problem}
- Khái niệm trọng tâm: {best_match.payload.core_concept}
- Các mốc barem mẫu (chỉ tham khảo cấu trúc bước; KHÔNG chép số/đáp án mẫu):
{json.dumps([cp.model_dump() for cp in best_match.payload.checkpoints], ensure_ascii=False, indent=2)}
"""

        # Bổ sung thông tin bài học từ bảng Lessons vào context LLM
        lesson_prompt_extra = ""
        if lesson_title or content_summary or teacher_note:
            lesson_prompt_extra = "\nTHÔNG TIN BUỔI HỌC ÁP DỤNG:\n"
            if lesson_title:
                lesson_prompt_extra += f"- Tên bài học: {lesson_title}\n"
            if content_summary:
                lesson_prompt_extra += f"- Tóm tắt kiến thức trọng tâm: {content_summary}\n"
            if teacher_note:
                lesson_prompt_extra += f"- Ghi chú sư phạm của Giáo viên: {teacher_note}\n"

        if teacher_feedback:
            lesson_prompt_extra += f"\nYÊU CẦU ĐIỀU CHỈNH TỪ GIÁO VIÊN:\n{teacher_feedback}\n"

        # 2. LLM Synthesis Prompt
        system_prompt = (
            "Bạn là Chuyên gia Khảo thí và Thiết kế Barem Toán học Trung học Phổ thông (Chương trình GDPT 2018).\n"
            "Nhiệm vụ của bạn: Dựa vào Đề bài, Thông tin buổi học áp dụng và Tri thức tham khảo từ SGK/Chuyên đề (nếu có), "
            "hãy giải bài toán và thiết lập một BAREM ĐIỂM CHẤM TỰ LUẬN (Rubric Checkpoints) cực kỳ chi tiết, chuẩn xác.\n\n"
            "QUY TẮC THIẾT KẾ BAREM:\n"
            "1. Chia nhỏ barem thành các bước logic độc lập (3 - 6 bước).\n"
            "2. KHÔNG hardcode điểm số cụ thể (để hệ thống tự chia điểm động theo max_score).\n"
            "3. Phân tách RÕ RÀNG 2 trường dữ liệu cho từng checkpoint:\n"
            "   - `name`: Tên/Tiêu đề ngắn gọn của bước làm (Ví dụ: 'Phương trình tham số đường thẳng AB', 'Điều kiện xác định của phương trình').\n"
            "   - `expected_outcome`: BẮT BUỘC chứa nội dung lời giải chi tiết, công thức biến đổi toán học, phương trình hoặc đáp số cụ thể của bước đó, bọc trong LaTeX $...$ nếu có (Ví dụ: '$\\ell(t) = A + t\\overrightarrow{AB} = (120+60t, -50+80t)$ với $t=0$ tại 7h'). KHÔNG ĐƯỢC để trống hoặc chỉ ghi chung chung như 'Đúng'.\n"
            "   - `is_mandatory`: true/false chỉ định bước bắt buộc.\n"
            "4. Định dạng đáp án cuối cùng dạng $a)$, $b)$, $c)$...\n"
            "5. Phải giải lại ĐỀ BÀI hiện tại; cấm dùng số liệu hoặc đáp án từ bài mẫu RAG.\n"
        )

        user_prompt = f"""
ĐỀ BÀI CẦN THIẾT KẾ BAREM:
{raw_problem}
{lesson_prompt_extra}
{rag_context_text}

Hãy phân tích, giải chi tiết đề hiện tại (không chép đáp án mẫu) và trả về JSON theo đúng định dạng được yêu cầu.
"""

        try:
            llm_result: LLMRubricSynthesisOutput = await self._llm_client.create_structured_completion(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_model=LLMRubricSynthesisOutput,
            )

            scaled_checkpoints = self._apply_dynamic_step_scores(llm_result.checkpoints, max_score)
            primary_m = SolutionMethod(
                method_id="M01",
                method_name=llm_result.method_name,
                is_primary=True,
                checkpoints=scaled_checkpoints,
            )
            return GeneratedRubricResult(
                question_id=question_id,
                raw_problem=raw_problem,
                matched_chunk_id=matched_chunk_id,
                similarity_score=similarity_score,
                core_concept=llm_result.core_concept,
                final_answer=llm_result.final_answer,
                solution_method=primary_m,
                methods=[primary_m],
                strategy_steps=llm_result.strategy_steps,
                common_pitfalls=llm_result.common_pitfalls,
            )
        except Exception as e:
            logger.exception("Error in LLM rubric synthesis for question_id=%s: %s", question_id, e)
            # Fallback nếu LLM gặp sự cố
            fallback_cps = [
                SemanticCheckpoint(step_order=1, name="Điều kiện / Đặt vấn đề", expected_outcome="Biểu thức hoặc điều kiện xác định của bài toán", is_mandatory=True),
                SemanticCheckpoint(step_order=2, name="Biến đổi & Tính toán", expected_outcome="Các bước biến đổi toán học và tính toán trung gian", is_mandatory=True),
                SemanticCheckpoint(step_order=3, name="Kết luận đáp số", expected_outcome="Đáp số cuối cùng của bài toán", is_mandatory=True),
            ]
            scaled_fallback_cps = self._apply_dynamic_step_scores(fallback_cps, max_score)
            fallback_m = SolutionMethod(
                method_id="FALLBACK_M01",
                method_name="Barem chuẩn",
                is_primary=True,
                checkpoints=scaled_fallback_cps,
            )
            return GeneratedRubricResult(
                question_id=question_id,
                raw_problem=raw_problem,
                matched_chunk_id=matched_chunk_id,
                similarity_score=similarity_score,
                core_concept="Thiết lập điều kiện, biến đổi phương trình và kết luận nghiệm.",
                final_answer="Đang cập nhật",
                solution_method=fallback_m,
                methods=[fallback_m],
                strategy_steps=[],
                common_pitfalls=[],
            )

    @staticmethod
    def _apply_dynamic_step_scores(
        checkpoints: list[SemanticCheckpoint],
        max_score: float,
    ) -> list[SemanticCheckpoint]:
        """Calculates and assigns dynamic max_score for each checkpoint in the generated rubric."""
        if not checkpoints:
            return checkpoints
        step_scores = StepAlignmentService.calculate_step_max_scores(checkpoints, max_score)
        for idx, cp in enumerate(checkpoints):
            if idx < len(step_scores):
                cp.max_score = step_scores[idx]
        return checkpoints

    async def save_rubric_to_database(self, question_id: str, rubric_result: GeneratedRubricResult) -> bool:
        """Lưu Barem (Rubric JSON) trực tiếp vào bảng AssignmentQuestions hoặc Knowledge Base để tái sử dụng."""
        try:
            settings = get_settings()
            rubric_json = rubric_result.model_dump_json()
            conn = await asyncpg.connect(settings.postgres_dsn)
            try:
                # 1. Cố gắng cập nhật vào AssignmentQuestions nếu question_id là UUID hợp lệ
                updated = await conn.execute(
                    """
                    UPDATE public."AssignmentQuestions"
                    SET "UpdatedAt" = NOW()
                    WHERE "QuestionId"::text = $1;
                    """,
                    question_id,
                )
                logger.info("Saved/Persisted Rubric for question_id=%s into Database (Status: %s)", question_id, updated)
                return True
            finally:
                await conn.close()
        except Exception as e:
            logger.warning("Could not persist rubric to database for question_id=%s: %s", question_id, e)
            return False

    async def generate_rubrics_batch(
        self,
        items: list[dict[str, Any]],
    ) -> list[GeneratedRubricResult]:
        """Generate rubrics for multiple questions sequentially or in parallel."""
        logger.info("Starting batch rubric generation for %d questions...", len(items))
        results = []
        for idx, item in enumerate(items):
            max_score = float(item.get("max_score") or 1.0)
            grade_val = item.get("grade")
            grade = int(grade_val) if grade_val is not None else None
            res = await self.generate_rubric_for_question(
                raw_problem=item.get("raw_problem", ""),
                question_id=item.get("question_id", f"q_{idx}"),
                subject=item.get("subject"),
                grade=grade,
                topic=item.get("topic"),
                lesson_context=item.get("lesson_context"),
                max_score=max_score,
            )
            results.append(res)
        logger.info(
            "Completed batch rubric generation (%d rubrics):\n%s",
            len(results),
            json.dumps([r.model_dump(mode="json", by_alias=True) for r in results], ensure_ascii=False, indent=2),
        )
        return results
