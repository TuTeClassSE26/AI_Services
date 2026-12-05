"""Toán 9 knowledge documents built from the reviewed learning-path bank (BackEnd LearningBank, `rubrics` command)."""

import json
from collections import Counter
from pathlib import Path

from app.schemas.chunk import DistilledRubricDocument
from app.services.essay_grading.chunking_service import ChunkingService
from app.services.essay_grading.knowledge_base_service import normalize_seed_item

SEED = Path(__file__).resolve().parents[2] / "data" / "seed_rubrics"


def _docs(folder: Path) -> list[DistilledRubricDocument]:
    docs = []
    for path in sorted(folder.rglob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for item in data if isinstance(data, list) else [data]:
            docs.append(DistilledRubricDocument(**normalize_seed_item(item)))
    return docs


def test_every_seed_rubric_parses_and_ids_are_unique():
    docs = _docs(SEED)
    duplicates = [doc_id for doc_id, n in Counter(d.id for d in docs).items() if n > 1]
    assert duplicates == []


def test_toan_9_bank_becomes_one_mcq_chunk_per_question_with_level_and_answer():
    folder = SEED / "9" / "math"
    assert (
        folder.is_dir()
    ), f"{folder} missing: the test image must copy data/seed_rubrics"
    docs = _docs(folder)
    assert len(docs) >= 380
    assert {d.metadata.subject for d in docs} == {"Toán"}
    assert {d.metadata.grade for d in docs} == {9}
    assert {d.metadata.question_type for d in docs} == {"mcq"}
    levels = Counter(d.metadata.difficulty_level for d in docs)
    assert set(levels) == {"Nhận biết", "Thông hiểu", "Vận dụng", "Vận dụng cao"}
    # Ten reviewed VietJack items plus the Vận dụng cao set written for TuteClass (BackEnd vdc_toan9.py).
    assert levels["Vận dụng cao"] >= 70
    written = [d for d in docs if d.id.startswith("TOAN_9_TUTECLASS_VDC_")]
    assert len(written) >= 60
    assert {d.metadata.difficulty_level for d in written} == {"Vận dụng cao"}
    assert all(d.raw_data.official_solution for d in written)
    # Every item states its answer; MCQs name the reviewed key among their options.
    for doc in docs:
        assert doc.distilled_rubric.final_answer
        assert doc.distilled_rubric.core_concept
        if doc.distilled_rubric.correct_option:
            assert doc.distilled_rubric.correct_option in doc.raw_data.options

    chunks = ChunkingService().split_documents(docs)
    assert len(chunks) == len(docs)
    text = chunks[0].embedding_text
    assert text.startswith("Môn học: Toán 9 | Chương")
    assert "Dạng câu: Trắc nghiệm" in text and "Đáp án:" in text
