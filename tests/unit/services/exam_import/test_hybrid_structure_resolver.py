"""Unit tests for HybridStructureResolver GPT-on-ambiguity behavior."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.schemas.exam_imports import (
    BlockType,
    Candidate,
    DocumentBlock,
    StructuredQuestion,
)
from app.services.exam_import.hybrid_structure_resolver import HybridStructureResolver
from app.services.exam_import.llm_structure_resolver import LLMStructureResolver


def _mcq_blocks() -> list[DocumentBlock]:
    return [
        DocumentBlock(
            block_id=uuid4(),
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. Cho hàm số y = f(x). Giá trị cực đại bằng:",
            candidates=[Candidate(source="mathpix", value="Câu 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="A. 1",
            candidates=[Candidate(source="mathpix", value="A. 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="B. 2",
            candidates=[Candidate(source="mathpix", value="B. 2", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="C. 3",
            candidates=[Candidate(source="mathpix", value="C. 3", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="D. 4",
            candidates=[Candidate(source="mathpix", value="D. 4", confidence=0.95)],
        ),
    ]


@pytest.mark.asyncio
async def test_hybrid_skips_gpt_when_parser_is_certain() -> None:
    llm = AsyncMock(spec=LLMStructureResolver)
    resolver = HybridStructureResolver(llm_resolver=llm)
    questions = await resolver.resolve(_mcq_blocks(), [])
    assert len(questions) == 1
    llm.resolve.assert_not_called()


@pytest.mark.asyncio
async def test_hybrid_calls_gpt_only_for_ambiguous_blocks() -> None:
    llm = AsyncMock(spec=LLMStructureResolver)
    llm.resolve.return_value = [
        StructuredQuestion(
            sequence=1, stem="Ambiguous stem", choices=[], source_block_ids=[]
        )
    ]
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Không có marker câu hỏi, chỉ đoạn văn.",
            candidates=[Candidate(source="mathpix", value="text", confidence=0.4)],
        )
    ]
    resolver = HybridStructureResolver(llm_resolver=llm)
    questions = await resolver.resolve(blocks, [])
    llm.resolve.assert_awaited()
    llm.classify_cut_questions.assert_not_called()
    assert questions


@pytest.mark.asyncio
async def test_hybrid_classifies_unknown_cut_without_reextract() -> None:
    llm = AsyncMock(spec=LLMStructureResolver)
    classified = StructuredQuestion(
        sequence=1,
        stem="Câu 1. Nội dung không rõ loại.",
        question_type="essay",
        choices=[],
        source_block_ids=[],
    )
    llm.classify_cut_questions.return_value = [classified]
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. Nội dung không rõ loại.",
            candidates=[Candidate(source="mathpix", value="Câu 1", confidence=0.95)],
        )
    ]
    resolver = HybridStructureResolver(llm_resolver=llm)
    questions = await resolver.resolve(blocks, [])
    llm.resolve.assert_not_called()
    llm.classify_cut_questions.assert_awaited()
    assert questions == [classified]


@pytest.mark.asyncio
async def test_hybrid_ignores_unassigned_leftover_without_cau_marker() -> None:
    llm = AsyncMock(spec=LLMStructureResolver)
    leftover = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="1. H2O là hợp chất",
        candidates=[Candidate(source="mathpix", value="1. H2O", confidence=0.95)],
    )
    resolver = HybridStructureResolver(llm_resolver=llm)
    questions = await resolver.resolve([leftover, *_mcq_blocks()], [])
    assert len(questions) == 1
    llm.resolve.assert_not_called()
    llm.classify_cut_questions.assert_not_called()


@pytest.mark.asyncio
async def test_hybrid_skips_gpt_when_header_and_certain_mcq() -> None:
    llm = AsyncMock(spec=LLMStructureResolver)
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="SỞ GIÁO DỤC VÀ ĐÀO TẠO",
            candidates=[Candidate(source="mathpix", value="header", confidence=0.95)],
        ),
        *_mcq_blocks(),
    ]
    resolver = HybridStructureResolver(llm_resolver=llm)
    questions = await resolver.resolve(blocks, [])
    assert len(questions) == 1
    llm.resolve.assert_not_called()


@pytest.mark.asyncio
async def test_hybrid_skips_gpt_when_table_confidence_is_zero() -> None:
    llm = AsyncMock(spec=LLMStructureResolver)
    table = "| A | B |\n| --- | --- |\n| 1 | 2 |"
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. Cho bảng sau:",
            candidates=[Candidate(source="mathpix", value="Câu 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TABLE,
            text=table,
            candidates=[Candidate(source="mathpix", value=table, confidence=0.0)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="A. 1",
            candidates=[Candidate(source="mathpix", value="A. 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="B. 2",
            candidates=[Candidate(source="mathpix", value="B. 2", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="C. 3",
            candidates=[Candidate(source="mathpix", value="C. 3", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="D. 4",
            candidates=[Candidate(source="mathpix", value="D. 4", confidence=0.95)],
        ),
    ]
    resolver = HybridStructureResolver(llm_resolver=llm)
    questions = await resolver.resolve(blocks, [])
    assert len(questions) == 1
    llm.resolve.assert_not_called()


@pytest.mark.asyncio
async def test_hybrid_keeps_document_order_across_sections() -> None:
    llm = AsyncMock(spec=LLMStructureResolver)
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="PHẦN I. TRẮC NGHIỆM",
            candidates=[Candidate(source="mathpix", value="PHẦN I", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. Cho hàm số y = f(x). Giá trị cực đại bằng:",
            candidates=[Candidate(source="mathpix", value="Câu 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="A. 1",
            candidates=[Candidate(source="mathpix", value="A. 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="B. 2",
            candidates=[Candidate(source="mathpix", value="B. 2", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="C. 3",
            candidates=[Candidate(source="mathpix", value="C. 3", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="D. 4",
            candidates=[Candidate(source="mathpix", value="D. 4", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="PHẦN II. ĐÚNG SAI",
            candidates=[Candidate(source="mathpix", value="PHẦN II", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="Câu 1. Xét các mệnh đề sau",
            candidates=[Candidate(source="mathpix", value="Câu 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="a) f(x) > 0",
            candidates=[Candidate(source="mathpix", value="a)", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="b) f'(x) < 0",
            candidates=[Candidate(source="mathpix", value="b)", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="c) đồ thị cắt Ox",
            candidates=[Candidate(source="mathpix", value="c)", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="d) hàm số đồng biến",
            candidates=[Candidate(source="mathpix", value="d)", confidence=0.95)],
        ),
    ]
    resolver = HybridStructureResolver(llm_resolver=llm)
    questions = await resolver.resolve(blocks, [])
    llm.resolve.assert_not_called()
    assert [q.sequence for q in questions] == [1, 1]
    labels = [
        str((q.metadata.get("section") or {}).get("label", "")).upper()
        for q in questions
    ]
    assert "I" in labels[0]
    assert "II" in labels[1]
    assert "Giá trị cực đại" in questions[0].stem
    assert "Xét các mệnh đề" in questions[1].stem


@pytest.mark.asyncio
async def test_hybrid_interleaved_sequence_still_follows_block_order() -> None:
    """PHẦN I Câu 1 then PHẦN II Câu 1, even though both are sequence=1."""
    llm = AsyncMock(spec=LLMStructureResolver)
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="PHẦN I. TRẮC NGHIỆM",
            candidates=[Candidate(source="mathpix", value="PHẦN I", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. Cho hàm số y = f(x). Giá trị cực đại bằng:",
            candidates=[Candidate(source="mathpix", value="Câu 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="A. 1",
            candidates=[Candidate(source="mathpix", value="A. 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="B. 2",
            candidates=[Candidate(source="mathpix", value="B. 2", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="C. 3",
            candidates=[Candidate(source="mathpix", value="C. 3", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="D. 4",
            candidates=[Candidate(source="mathpix", value="D. 4", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 2. Tính đạo hàm của x^2.",
            candidates=[Candidate(source="mathpix", value="Câu 2", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="A. 2x",
            candidates=[Candidate(source="mathpix", value="A. 2x", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="B. x",
            candidates=[Candidate(source="mathpix", value="B. x", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="C. 1",
            candidates=[Candidate(source="mathpix", value="C. 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="D. 0",
            candidates=[Candidate(source="mathpix", value="D. 0", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="PHẦN II. ĐÚNG SAI",
            candidates=[Candidate(source="mathpix", value="PHẦN II", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="Câu 1. Xét các mệnh đề sau",
            candidates=[Candidate(source="mathpix", value="Câu 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="a) f(x) > 0",
            candidates=[Candidate(source="mathpix", value="a)", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="b) f'(x) < 0",
            candidates=[Candidate(source="mathpix", value="b)", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="c) đồ thị cắt Ox",
            candidates=[Candidate(source="mathpix", value="c)", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=2,
            block_type=BlockType.TEXT,
            text="d) hàm số đồng biến",
            candidates=[Candidate(source="mathpix", value="d)", confidence=0.95)],
        ),
    ]
    resolver = HybridStructureResolver(llm_resolver=llm)
    questions = await resolver.resolve(blocks, [])
    assert [q.sequence for q in questions] == [1, 2, 1]
    stems = [q.stem for q in questions]
    assert stems[0].startswith("Cho hàm số") or "cực đại" in stems[0]
    assert "đạo hàm" in stems[1]
    assert "mệnh đề" in stems[2]


@pytest.mark.asyncio
async def test_hybrid_skips_gpt_for_instructions_and_true_false() -> None:
    llm = AsyncMock(spec=LLMStructureResolver)
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="PHẦN II",
            candidates=[Candidate(source="mathpix", value="PHẦN II", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Trong mỗi ý a), b), c), d) ở mỗi câu, thí sinh chọn đúng hoặc sai.",
            candidates=[
                Candidate(source="mathpix", value="instruction", confidence=0.95)
            ],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. Sóng điện từ được ứng dụng nhiều.",
            candidates=[Candidate(source="mathpix", value="Câu 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="a) Sóng điện từ là sóng ngang.",
            candidates=[Candidate(source="mathpix", value="a)", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="b) Không thể tạo ra hiện tượng giao thoa.",
            candidates=[Candidate(source="mathpix", value="b)", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="c) Cảm ứng từ có hướng nam - bắc.",
            candidates=[Candidate(source="mathpix", value="c)", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="d) Điện trường và cảm ứng từ ngược pha.",
            candidates=[Candidate(source="mathpix", value="d)", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text=r"\section*{PHẦN III. Thí sinh trả lời từ câu 1 đến câu 1}",
            candidates=[Candidate(source="mathpix", value="PHẦN III", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Sử dụng các thông tin sau cho câu 1 và câu 2.",
            candidates=[Candidate(source="mathpix", value="shared", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Một khung dây dẫn phẳng, kín.",
            candidates=[Candidate(source="mathpix", value="passage", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. Suất điện động cảm ứng trong khung dây là x. Tìm x.",
            candidates=[
                Candidate(source="mathpix", value="Câu 1 essay", confidence=0.95)
            ],
        ),
    ]
    resolver = HybridStructureResolver(llm_resolver=llm)
    questions = await resolver.resolve(blocks, [])
    llm.classify_cut_questions.assert_not_called()
    llm.resolve.assert_not_called()
    assert len(questions) == 2
    assert questions[0].question_type == "true_false"
    assert questions[0].choices == []
    assert [item.id for item in questions[0].statements] == ["a", "b", "c", "d"]
    assert questions[1].question_type == "essay"
    assert "Sử dụng các thông tin" not in questions[1].stem
    assert "khung dây dẫn phẳng" in questions[1].stem


@pytest.mark.asyncio
async def test_hybrid_skips_gpt_for_shared_table_questions_17_and_18() -> None:
    llm = AsyncMock(spec=LLMStructureResolver)
    table = (
        r"\begin{tabular}[t]{|c|c|}"
        r"\hline thế điện cực chuẩn & $E^\circ$ \\ \hline"
        r"$\mathrm{Zn}^{2+}/\mathrm{Zn}$ & $-0,76$ \\ \hline"
        r"\end{tabular}"
    )
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. Cho hàm số y = f(x). Giá trị cực đại bằng:",
            candidates=[Candidate(source="mathpix", value="Câu 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="A. 1",
            candidates=[Candidate(source="mathpix", value="A. 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="B. 2",
            candidates=[Candidate(source="mathpix", value="B. 2", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="C. 3",
            candidates=[Candidate(source="mathpix", value="C. 3", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="D. 4",
            candidates=[Candidate(source="mathpix", value="D. 4", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text=(
                "Sử dụng thông tin ở bảng dưới đây để trả lời các câu 17 – 18: "
                "Cho bảng giá trị thế điện cực chuẩn của một số hệ oxi hóa khử:"
            ),
            candidates=[
                Candidate(source="mathpix", value="shared 17-18", confidence=0.95)
            ],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text=table,
            candidates=[Candidate(source="mathpix", value="tabular", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 17. Pin điện hóa có suất điện động lớn nhất là:",
            candidates=[Candidate(source="mathpix", value="Câu 17", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="A. Zn–Cu",
            candidates=[Candidate(source="mathpix", value="A", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="B. Fe–Cu",
            candidates=[Candidate(source="mathpix", value="B", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="C. Ag–Cu",
            candidates=[Candidate(source="mathpix", value="C", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="D. Al–Cu",
            candidates=[Candidate(source="mathpix", value="D", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 18. Kim loại nào dễ bị oxi hóa nhất?",
            candidates=[Candidate(source="mathpix", value="Câu 18", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="A. Zn",
            candidates=[Candidate(source="mathpix", value="A", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="B. Fe",
            candidates=[Candidate(source="mathpix", value="B", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="C. Cu",
            candidates=[Candidate(source="mathpix", value="C", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="D. Ag",
            candidates=[Candidate(source="mathpix", value="D", confidence=0.95)],
        ),
    ]
    resolver = HybridStructureResolver(llm_resolver=llm)
    questions = await resolver.resolve(blocks, [])
    llm.classify_cut_questions.assert_not_called()
    llm.resolve.assert_not_called()
    assert [question.sequence for question in questions] == [1, 17, 18]
    assert all(question.question_type == "mcq" for question in questions)
    assert "thế điện cực" in questions[1].stem
    assert "thế điện cực" in questions[2].stem
    assert "Sử dụng thông tin" not in questions[1].stem
