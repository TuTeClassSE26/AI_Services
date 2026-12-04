"""Seed items from the SBT batch: MCQ layout and loose checkpoint layouts."""

from app.schemas.chunk import DistilledRubricDocument
from app.services.essay_grading.chunking_service import ChunkingService
from app.services.essay_grading.seed_normalizer import normalize_seed_item

MCQ_ITEM = {
    "metadata": {
        "id": "HOAHOC_10_SBT_C01_B01_001",
        "subject": "Hóa học",
        "grade": 10,
        "topic": "Chương 1: Cấu tạo nguyên tử",
        "sub_topic": "Bài 1: Thành phần của nguyên tử",
        "question_type": "mcq",
        "source_type": "SBT",
    },
    "raw_data": {
        "raw_problem": "Phát biểu nào sau đây không đúng?",
        "options": {
            "A": "Đúng 1",
            "B": "Nguyên tử đặc khít",
            "C": "Đúng 2",
            "D": "Đúng 3",
        },
        "official_solution": "Đáp án đúng là: B",
    },
    "distilled_rubric": {
        "core_concept": "Nguyên tử có cấu trúc rỗng.",
        "correct_option": "B",
        "final_answer": "Đáp án B",
        "explanation": "Nguyên tử rỗng, không đặc khít.",
        "common_pitfalls": "Nhầm nguyên tử đặc khít.",
    },
}


def test_mcq_item_keeps_options_and_answer() -> None:
    doc = DistilledRubricDocument(**normalize_seed_item(MCQ_ITEM))
    chunks = ChunkingService().split_document(doc)

    assert doc.id == "HOAHOC_10_SBT_C01_B01_001"
    assert len(chunks) == 1
    payload = chunks[0].payload
    assert payload.question_type == "mcq"
    assert payload.options["B"] == "Nguyên tử đặc khít"
    assert payload.correct_option == "B"
    assert payload.common_pitfalls == ["Nhầm nguyên tử đặc khít."]
    assert "B. Nguyên tử đặc khít" in chunks[0].embedding_text
    assert payload.model_dump()["questionType"] == "mcq"


def test_loose_checkpoint_layouts_are_mapped() -> None:
    item = {
        "id": "X_001",
        "metadata": {"subject": "Hóa học", "grade": 12, "topic": "Chương 7"},
        "raw_data": {"raw_problem": "Đề", "official_solution": "Giải"},
        "distilled_rubric": {
            "core_concept": "C",
            "final_answer": "F",
            "methods": [
                {
                    "method_name": "M",
                    "checkpoints": [
                        {"step_description": "Ý a", "expected_output": "Kết quả a"},
                        {"step_description": "Chỉ mô tả"},
                        {"description": "Mô tả", "points": 0.25, "is_mandatory": True},
                        {
                            "step": 4,
                            "sub_goal": "Mục tiêu",
                            "criterion": "Tiêu chí",
                            "key_indicators": ["k1", "k2"],
                        },
                    ],
                }
            ],
        },
    }
    doc = DistilledRubricDocument(**normalize_seed_item(item))
    cps = doc.distilled_rubric.methods[0].checkpoints

    assert doc.metadata.question_type == "essay"
    assert [(c.name, c.expected_outcome) for c in cps] == [
        ("Ý a", "Kết quả a"),
        ("Bước 2", "Chỉ mô tả"),
        ("Bước 3", "Mô tả"),
        ("Mục tiêu", "Tiêu chí"),
    ]
    assert cps[3].step_order == 4
    assert cps[3].criteria == "k1; k2"
    assert cps[2].max_score == 0.0
