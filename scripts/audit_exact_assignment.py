"""Kiểm tra và chạy RAG CHÍNH XÁC cho duy nhất Đề thi AssignmentId = 2b580a7f-33a9-4df0-b631-6e31578d6990."""

import asyncio
import logging
import sys
from datetime import datetime
from pathlib import Path
import asyncpg

from app.clients.voyage_client import VoyageClient
from app.core.config import get_settings
from app.services.embedding_service import EmbeddingService
from app.services.essay_grading.retrieval_service import HybridRetrievalService

LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "rag_verification_audit.log"

file_handler = logging.FileHandler(
    LOG_FILE, encoding="utf-8", mode="w"
)  # Ghi đè file log cho sạch
file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))

console_handler = logging.StreamHandler(sys.stdout)
console_handler.setFormatter(
    logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
)

logger = logging.getLogger("EXACT_ASSIGNMENT_RAG")
logger.setLevel(logging.INFO)
logger.addHandler(file_handler)
logger.addHandler(console_handler)


TARGET_ASSIGNMENT_ID = "2b580a7f-33a9-4df0-b631-6e31578d6990"


async def main():
    settings = get_settings()
    logger.info("=" * 95)
    logger.info("=== KIỂM TOÁN RAG CHÍNH XÁC CHO ĐỀ THI: %s ===", TARGET_ASSIGNMENT_ID)
    logger.info("=" * 95)

    conn = await asyncpg.connect(settings.postgres_dsn)
    try:
        # Lấy thông tin Assignment
        assignment_row = await conn.fetchrow(
            """SELECT "AssignmentId", "Title", "Description", "Status" 
               FROM public."Assignments" 
               WHERE "AssignmentId" = $1;""",
            TARGET_ASSIGNMENT_ID,
        )

        if not assignment_row:
            logger.error(
                "Không tìm thấy AssignmentId = %s trong database!", TARGET_ASSIGNMENT_ID
            )
            return

        logger.info("Tiêu đề đề thi : %s", assignment_row["Title"])
        logger.info("Mô tả          : %s", assignment_row["Description"])
        logger.info("Trạng thái     : %s", assignment_row["Status"])

        # Lấy toàn bộ câu hỏi ESSAY của đề này
        questions = await conn.fetch(
            """SELECT "QuestionId", "OrderIndex", "QuestionType", "Content", "Score" 
               FROM public."AssignmentQuestions" 
               WHERE "AssignmentId" = $1 AND "QuestionType" = 'ESSAY' AND "IsDeleted" = false
               ORDER BY "OrderIndex" ASC;""",
            TARGET_ASSIGNMENT_ID,
        )

        logger.info("Số câu tự luận (ESSAY) trong đề: %d câu\n", len(questions))

        embedding_service = EmbeddingService(
            client=VoyageClient(settings), settings=settings
        )
        retrieval_service = HybridRetrievalService(
            settings=settings, embedding_service=embedding_service
        )

        for q in questions:
            q_id = str(q["QuestionId"])
            order_idx = q["OrderIndex"]
            content = q["Content"].strip()
            score = float(q["Score"])

            logger.info("-" * 90)
            logger.info(
                "📝 CÂU %d (QuestionId: %s | MaxScore: %.2fđ)", order_idx, q_id, score
            )
            logger.info("   [Nội dung đề bài]:\n%s", content)

            query_text = f"Môn: Toán - Lớp 10. Đề bài: {content}"
            results = await retrieval_service.retrieve_reference_rubrics(
                query_text=query_text,
                subject="Toán",
                grade=10,
                top_k=3,
            )

            if not results:
                logger.warning("   ❌ Không tìm thấy chunk RAG nào trong Vector DB!")
                continue

            logger.info(
                "   🎯 [DANH SÁCH TOP %d CHUNKS LIÊN QUAN TÌM THẤY]:", len(results)
            )
            for idx, item in enumerate(results, 1):
                chunk_id = item.chunk_id
                chapter_name = "Toán 10"
                if "_C01_" in chunk_id or "_C1_" in chunk_id:
                    chapter_name = "Chương 1: Mệnh đề & Tập hợp"
                elif "_C02_" in chunk_id or "_C2_" in chunk_id:
                    chapter_name = "Chương 2: Bất phương trình & Hệ BPT bậc nhất hai ẩn"
                elif "_C03_" in chunk_id or "_C3_" in chunk_id:
                    chapter_name = "Chương 3: Hệ thức lượng trong tam giác"
                elif "_C04_" in chunk_id or "_C4_" in chunk_id:
                    chapter_name = "Chương 4: Vectơ & Các phép toán vectơ"
                elif "_C05_" in chunk_id or "_C5_" in chunk_id:
                    chapter_name = (
                        "Chương 5: Các số đặc trưng của mẫu số liệu không ghép nhóm"
                    )

                prefix = "   TOP 1 (Tốt nhất)" if idx == 1 else f"   TOP {idx}"
                logger.info(
                    "   ┌─ %s: Mã [%s] | %s | Loại: %s",
                    prefix,
                    item.chunk_id,
                    chapter_name,
                    item.chunk_type,
                )
                logger.info(
                    "   │  ├─ Điểm tương đồng: Final=%.4f (Vector=%.4f, Từ khóa=%.4f, Meta=%.2f)",
                    item.final_score,
                    item.vector_score,
                    item.lexical_score,
                    item.metadata_score,
                )
                logger.info("   │  ├─ Khái niệm      : %s", item.payload.core_concept)
                logger.info("   │  ├─ Đáp án mẫu SGK : %s", item.payload.final_answer)
                logger.info(
                    "   │  └─ Barem mẫu      : %d bước checkpoints",
                    len(item.payload.checkpoints),
                )
                if idx == 1:
                    for cp in item.payload.checkpoints:
                        logger.info(
                            "   │     * [Bước %d] %s -> %s",
                            cp.step_order,
                            cp.name,
                            cp.expected_outcome,
                        )
                logger.info("   └" + "─" * 70)

            await asyncio.sleep(2.5)  # Tránh dính Voyage rate limit

    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
