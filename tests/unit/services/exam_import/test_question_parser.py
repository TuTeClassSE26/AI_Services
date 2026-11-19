"""Unit tests for the deterministic Vietnamese exam question parser."""

from uuid import uuid4

from app.schemas.exam_imports import BlockType, BoundingBox, Candidate, DocumentBlock
from app.services.exam_import.question_parser import DeterministicQuestionParser


def _block(
    text: str,
    *,
    page: int = 1,
    kind: BlockType = BlockType.TEXT,
    confidence: float | None = 0.9,
    metadata: dict[str, object] | None = None,
) -> DocumentBlock:
    candidates = []
    if confidence is not None:
        candidates = [
            Candidate(source="mathpix", value=text or "[block]", confidence=confidence)
        ]
    return DocumentBlock(
        block_id=uuid4(),
        page_number=page,
        block_type=kind,
        text=text,
        candidates=candidates,
        metadata=dict(metadata or {}),
    )


def test_parser_extracts_mcq_a_to_d() -> None:
    blocks = [
        _block("Câu 1. Cho hàm số y = f(x). Giá trị cực đại bằng:"),
        _block("A. 1"),
        _block("B. 2"),
        _block("C. 3"),
        _block("D. 4"),
        _block("Câu 2. Tính đạo hàm"),
        _block("A. 2x"),
        _block("B. x"),
        _block("C. 1"),
        _block("D. 0"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.certain_questions) == 2
    assert parsed.ambiguous_questions == ()
    first, second = parsed.certain_questions
    assert first.sequence == 1
    assert first.question_type == "mcq"
    assert [choice.label for choice in first.choices] == ["A", "B", "C", "D"]
    assert second.sequence == 2


def test_parser_keeps_true_false_as_one_question() -> None:
    blocks = [
        _block("PHẦN II. ĐÚNG SAI"),
        _block("Câu 1. Xét các mệnh đề sau"),
        _block("a) f(x) > 0"),
        _block("b) f'(x) < 0"),
        _block("c) đồ thị cắt Ox"),
        _block("d) hàm số đồng biến"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.questions) == 1
    question = parsed.questions[0]
    assert question.sequence == 1
    assert question.question_type == "true_false"
    assert question.choices == []
    assert [item.id for item in question.statements] == ["a", "b", "c", "d"]
    assert "f(x) > 0" in question.statements[0].content
    assert "a)" not in question.stem
    assert "Xét các mệnh đề sau" in question.stem


def test_parser_essay_has_no_choices() -> None:
    blocks = [
        _block("PHẦN III"),
        _block("Câu 1. Chứng minh rằng hàm số đạt cực trị tại x = 1."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.certain_questions) == 1
    assert parsed.certain_questions[0].choices == []
    assert parsed.certain_questions[0].question_type == "essay"


def test_parser_essay_section_keeps_subparts_in_stem() -> None:
    blocks = [
        _block("PHẦN IV. TỰ LUẬN"),
        _block("Câu 1. Cho hàm số y = f(x)."),
        _block("a) Tính f'(x)."),
        _block("b) Chứng minh hàm số đồng biến."),
        _block("c) Tìm cực trị."),
        _block("d) Vẽ bảng biến thiên."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.certain_questions) == 1
    question = parsed.certain_questions[0]
    assert question.question_type == "essay"
    assert question.choices == []
    assert "a) Tính f'(x)." in question.stem
    assert "b) Chứng minh hàm số đồng biến." in question.stem
    assert "c) Tìm cực trị." in question.stem
    assert "d) Vẽ bảng biến thiên." in question.stem


def test_parser_keeps_question_across_pages() -> None:
    blocks = [
        _block("Câu 1. Cho hình vẽ bên.", page=1),
        _block("A. 1", page=1),
        _block("B. 2", page=2),
        _block("C. 3", page=2),
        _block("D. 4", page=2),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    question = parsed.certain_questions[0]
    pages = {
        block.page_number
        for block in blocks
        if block.block_id in question.source_block_ids
    }
    assert pages == {1, 2}


def test_parser_keeps_markdown_table_and_image_once() -> None:
    table = (
        "| Thời gian (phút) | [0;15) | [15;30) |\n"
        "| :--- | :--- | :--- |\n"
        "| Số người | 8 | 12 |"
    )
    blocks = [
        _block("Câu 1. Một trạm y tế ghi nhận số phút tập thể dục."),
        _block(table, kind=BlockType.TABLE),
        _block("Mốt của mẫu số liệu ghép nhóm trên thuộc nhóm nào sau đây?"),
        _block("A. [15;30)."),
        _block("B. [0;15)."),
        _block("C. [30;45)."),
        _block("D. [45;60)."),
        _block(r"Câu 2. Cho hàm số \(y=f(x)\) có đồ thị."),
        _block("![](fig_001.png)", kind=BlockType.IMAGE),
        _block("Giá trị cực đại của hàm số là"),
        _block("A. -1."),
        _block("B. 1."),
        _block("C. -2."),
        _block("D. 2."),
        _block(r"Câu 3. Cho tứ diện $ABCD$ có $G$ là trọng tâm."),
        _block(r"A. $\overrightarrow{AG}=\frac{1}{2}(\overrightarrow{AB})$"),
        _block(r"B. $\overrightarrow{AG}=\frac{1}{3}(\overrightarrow{AB})$"),
        _block(r"C. $\overrightarrow{AG}=\frac{1}{4}(\overrightarrow{AB})$"),
        _block(r"D. $\overrightarrow{AG}=\overrightarrow{AB}$"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [q.sequence for q in parsed.certain_questions] == [1, 2, 3]
    first, second, third = parsed.certain_questions
    assert "[table:" not in first.stem
    assert first.stem.count("| Thời gian (phút) |") == 1
    assert "Mốt của mẫu" in first.stem
    assert second.image == "fig_001.png"
    assert "![](fig_001.png)" in second.stem
    assert "[image:" not in second.stem
    assert "$y=f(x)$" in second.stem
    assert r"\overrightarrow{AG}" in third.choices[0].content


def test_parser_keeps_math_gfm_table_in_stem() -> None:
    table = (
        "| Thời gian (phút) | [0;15) | [15;30) |\n"
        "| :--- | :--- | :--- |\n"
        "| Số người | 8 | 12 |"
    )
    blocks = [
        _block("Câu 1. Lập thành bảng ghép nhóm sau:"),
        _block(table, kind=BlockType.TABLE),
        _block("Mốt thuộc nhóm nào sau đây?"),
        _block("A. [15;30)."),
        _block("B. [0;15)."),
        _block("C. [30;45)."),
        _block("D. [45;60)."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    stem = parsed.certain_questions[0].stem
    assert "| Thời gian (phút) | [0;15) | [15;30) |" in stem
    assert "| Số người | 8 | 12 |" in stem
    assert "\\begin{tabular}" not in stem
    assert "[table:" not in stem


def test_parser_keeps_gfm_table_rows_together_inside_text_block() -> None:
    text = (
        "Câu 1. Lập thành bảng ghép nhóm sau:\n"
        "| Thời gian (phút) | [0;15) | [15;30) |\n"
        "| :--- | :--- | :--- |\n"
        "| Số người | 8 | 12 |\n"
        "Mốt thuộc nhóm nào sau đây?"
    )
    blocks = [
        _block(text),
        _block("A. [15;30)."),
        _block("B. [0;15)."),
        _block("C. [30;45)."),
        _block("D. [45;60)."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    stem = parsed.certain_questions[0].stem
    assert (
        "| Thời gian (phút) | [0;15) | [15;30) |\n"
        "| :--- | :--- | :--- |\n"
        "| Số người | 8 | 12 |"
    ) in stem
    assert "\\begin{tabular}" not in stem


def test_parser_keeps_gfm_table_smiles_and_math_in_stem() -> None:
    table = (
        "| Hợp chất | Cấu trúc | Công thức |\n"
        "| :--- | :--- | :--- |\n"
        "| Pyrrole | <smiles>c1cc[nH]c1</smiles> | $C_4H_5N$<br>hetero |\n"
    )
    blocks = [
        _block("Câu 1. Cho bảng sau:"),
        _block(table, kind=BlockType.TABLE),
        _block("Chọn đáp án đúng."),
        _block("A. Pyrrole."),
        _block("B. Furan."),
        _block("C. Thiophene."),
        _block("D. Pyridine."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    stem = parsed.certain_questions[0].stem
    assert "<smiles>c1cc[nH]c1</smiles>" in stem
    assert "[nH]" in stem
    assert "$C_4H_5N$" in stem
    assert "<br>" in stem
    assert "[table:" not in stem


def test_parser_does_not_convert_leftover_latex_tabular_in_stem() -> None:
    latex = (
        r"\begin{tabular}[t]{|l|l|l|} \hline Thời gian (phút) & [0;15) & [15;30) \\ "
        r"\hline Số người & 8 & 12 \\ \hline \end{tabular}"
    )
    blocks = [
        _block("Câu 1. Lập thành bảng ghép nhóm sau:"),
        _block(latex, kind=BlockType.TABLE),
        _block("Mốt thuộc nhóm nào sau đây?"),
        _block("A. [15;30)."),
        _block("B. [0;15)."),
        _block("C. [30;45)."),
        _block("D. [45;60)."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    stem = parsed.certain_questions[0].stem
    assert "\\begin{tabular}" in stem
    assert "Mốt thuộc nhóm" in stem


def test_parser_accepts_two_and_five_choice_mcq() -> None:
    blocks = [
        _block("Câu 1. Chọn đáp án đúng"),
        _block("A. 1"),
        _block("B. 2"),
        _block("Câu 2. Chọn đáp án đúng"),
        _block("A. 1"),
        _block("B. 2"),
        _block("C. 3"),
        _block("D. 4"),
        _block("E. 5"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.certain_questions] == [1, 2]
    assert parsed.ambiguous_questions == ()
    first, second = parsed.certain_questions
    assert [choice.label for choice in first.choices] == ["A", "B"]
    assert first.question_type == "mcq"
    assert [choice.label for choice in second.choices] == ["A", "B", "C", "D", "E"]


def test_parser_extracts_itemize_mcq_choices_and_keeps_stem_clean() -> None:
    blocks = [
        _block(
            r"Câu 9. Trong các hàm số sau, hàm số nào đồng biến trên \(\mathbb{R}\)? "
            r"\begin{itemize} "
            r"\item[A.] \(y=x\) "
            r"\item[B.] \(y=x^{2}\) "
            r"\item[C.] \(y=x^{3}\) "
            r"\item[D.] \(y=\sin x\) "
            r"\end{itemize}"
        ),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.certain_questions) == 1
    question = parsed.certain_questions[0]
    assert question.sequence == 9
    assert [choice.label for choice in question.choices] == ["A", "B", "C", "D"]
    assert "\\begin{itemize}" not in question.stem
    assert "\\item" not in question.stem
    assert "đồng biến" in question.stem
    assert "$y=x$" in question.choices[0].content


def test_parser_ignores_orphan_itemize_choice_without_question() -> None:
    parsed = DeterministicQuestionParser().parse([_block(r"\item[D.] leftover")])
    assert parsed.questions == ()
    assert parsed.unassigned_block_ids != ()


def test_parser_does_not_create_question_from_leftover_item_d() -> None:
    blocks = [
        _block("Câu 1. Chọn đáp án đúng"),
        _block("A. 1"),
        _block("B. 2"),
        _block("C. 3"),
        _block("D. 4"),
        _block(r"\item[D.] leftover duplicate", page=2),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.questions] == [1]
    question = parsed.questions[0]
    assert [choice.label for choice in question.choices] == ["A", "B", "C", "D"]
    assert "leftover" not in question.stem
    assert "leftover" not in question.choices[-1].content


def test_parser_merges_page_split_itemize_choices_into_one_mcq() -> None:
    blocks = [
        _block(
            r"Câu 8. Cho hàm số $y=f(x)$. "
            r"\begin{itemize} "
            r"\item[A.] $y=x$ "
            r"\item[B.] $y=x^2$ "
        ),
        _block(
            r"\item[C.] $y=x^3$ " r"\item[D.] $y=\sin x$ " r"\end{itemize}",
            page=2,
        ),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.certain_questions) == 1
    question = parsed.certain_questions[0]
    assert question.sequence == 8
    assert [choice.label for choice in question.choices] == ["A", "B", "C", "D"]
    assert "\\begin{itemize}" not in question.stem
    assert "$y=x^3$" in question.choices[2].content


def test_parser_renders_statement_combination_mcq_without_raw_itemize() -> None:
    blocks = [
        _block("Câu 7. Cho các phát biểu sau:"),
        _block(
            r"\begin{itemize} "
            r"\item[(a)] PVC là polymer nhiệt dẻo. "
            r"\item[(b)] Teflon bền với axit. "
            r"\item[(c)] Polimer hóa etilen cho PE. "
            r"\item[(d)] PVC bị "
            r"\end{itemize}"
        ),
        _block(
            "bốc cháy của PVC.",
            metadata={
                "mathpix_subtype": "continues_line_space",
                "mathpix_type": "text",
            },
        ),
        _block("Các phát biểu đúng là"),
        _block("A. (a), (b), (c)."),
        _block("B. (a), (b), (d)."),
        _block("C. (a), (c), (d)."),
        _block("D. (b), (c), (d)."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.certain_questions) == 1
    question = parsed.certain_questions[0]
    assert question.question_type == "mcq"
    assert [choice.label for choice in question.choices] == ["A", "B", "C", "D"]
    assert question.choices[0].content.startswith("(a), (b), (c).")
    assert "\\begin{itemize}" not in question.stem
    assert "\\item[" not in question.stem
    assert "a) PVC là polymer nhiệt dẻo." in question.stem
    assert "b) Teflon bền với axit." in question.stem
    assert "c) Polimer hóa etilen cho PE." in question.stem
    assert "d) PVC bị bốc cháy của PVC." in question.stem
    assert "Các phát biểu đúng là" in question.stem


def test_parser_uses_list_item_then_multiple_choice_block_as_mcq() -> None:
    blocks = [
        _block("Câu 7. Cho các phát biểu sau:"),
        _block("(a) PVC là polymer.", metadata={"mathpix_type": "list_item"}),
        _block("(b) Teflon bền hóa học.", metadata={"mathpix_type": "list_item"}),
        _block(
            "(c) PE được điều chế từ etilen.", metadata={"mathpix_type": "list_item"}
        ),
        _block("(d) PVC bị oxi hóa.", metadata={"mathpix_type": "list_item"}),
        _block("Các phát biểu đúng là"),
        _block(
            "A. (a), (b), (c).",
            metadata={
                "parent_id": "61",
                "parent_mathpix_type": "multiple_choice_block",
            },
        ),
        _block(
            "B. (a), (b), (d).",
            metadata={
                "parent_id": "61",
                "parent_mathpix_type": "multiple_choice_block",
            },
        ),
        _block(
            "C. (a), (c), (d).",
            metadata={
                "parent_id": "61",
                "parent_mathpix_type": "multiple_choice_block",
            },
        ),
        _block(
            "D. (b), (c), (d).",
            metadata={
                "parent_id": "61",
                "parent_mathpix_type": "multiple_choice_block",
            },
        ),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    question = parsed.certain_questions[0]
    assert question.question_type == "mcq"
    assert "\\item[" not in question.stem
    assert "a) PVC là polymer." in question.stem
    assert [choice.label for choice in question.choices] == ["A", "B", "C", "D"]


def test_parser_keeps_two_column_reading_order() -> None:
    blocks: list[DocumentBlock] = []
    for seq in list(range(1, 6)) + list(range(6, 12)):
        blocks.extend(
            [
                _block(f"Câu {seq}. Nội dung câu {seq}"),
                _block("A. 1"),
                _block("B. 2"),
                _block("C. 3"),
                _block("D. 4"),
            ]
        )
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.certain_questions] == list(
        range(1, 12)
    )
    assert parsed.ambiguous_questions == ()


def test_parser_does_not_create_question_from_header() -> None:
    blocks = [
        _block("SỞ GIÁO DỤC VÀ ĐÀO TẠO HÀ NỘI"),
        _block("ĐỀ KIỂM TRA CUỐI KỲ"),
        _block("Câu 1. Chọn đáp án đúng"),
        _block("A. 1"),
        _block("B. 2"),
        _block("C. 3"),
        _block("D. 4"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.questions] == [1]
    question = parsed.certain_questions[0]
    assert "SỞ GIÁO DỤC" not in question.stem
    assert "ĐỀ KIỂM TRA" not in question.stem
    assert parsed.unassigned_block_ids == ()


def test_parser_table_confidence_zero_is_not_low_ocr() -> None:
    table = "| Thời gian (phút) | [0;15) |\n" "| :--- | :--- |\n" "| Số người | 8 |"
    blocks = [
        _block("Câu 1. Cho bảng sau:"),
        _block(table, kind=BlockType.TABLE, confidence=0.0),
        _block("Mốt thuộc nhóm nào?"),
        _block("A. [15;30)."),
        _block("B. [0;15)."),
        _block("C. [30;45)."),
        _block("D. [45;60)."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.certain_questions) == 1
    assert parsed.ambiguous_questions == ()
    assert "low_confidence" not in parsed.certain_questions[0].metadata.get(
        "ambiguous_reasons", []
    )


def test_parser_substatements_without_section_or_choices_are_essay() -> None:
    blocks = [
        _block("Câu 1. Xét các mệnh đề sau"),
        _block("a) f(x) > 0"),
        _block("b) f'(x) < 0"),
        _block("c) đồ thị cắt Ox"),
        _block("d) hàm số đồng biến"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert parsed.ambiguous_questions == ()
    question = parsed.certain_questions[0]
    assert question.question_type == "true_false"
    assert question.choices == []
    assert [item.id for item in question.statements] == ["a", "b", "c", "d"]
    assert "a)" not in question.stem


def test_document_markdown_keeps_extractor_array_order() -> None:
    from app.services.exam_import.llm_structure_resolver import (
        _document_markdown_from_blocks,
    )

    left = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="Câu 1. Cột trái",
        bbox=BoundingBox(x=0.05, y=0.10, width=0.40, height=0.10),
    )
    right = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="Câu 6. Cột phải",
        bbox=BoundingBox(x=0.55, y=0.05, width=0.40, height=0.10),
    )
    markdown = _document_markdown_from_blocks([left, right])
    assert markdown.index("Câu 1") < markdown.index("Câu 6")


def test_parser_van_dung_cao_is_purpose_not_essay() -> None:
    blocks = [
        _block("PHẦN II. VẬN DỤNG CAO"),
        _block("Câu 1. Cho hàm số y = f(x). Giá trị cực đại bằng:"),
        _block("A. 1"),
        _block("B. 2"),
        _block("C. 3"),
        _block("D. 4"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.certain_questions) == 1
    question = parsed.certain_questions[0]
    assert question.question_type == "mcq"
    section = question.metadata["section"]
    assert section["purpose"] == "van_dung_cao"
    assert section["kind"] is None
    assert "II" in str(section["label"]).upper()
    assert "VẬN DỤNG CAO" in str(section["title"]).upper()


def test_parser_nhan_biet_section_stays_mcq() -> None:
    blocks = [
        _block("PHẦN A. NHẬN BIẾT"),
        _block("Câu 1. Chọn đáp án đúng"),
        _block("A. 1"),
        _block("B. 2"),
        _block("C. 3"),
        _block("D. 4"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    question = parsed.certain_questions[0]
    assert question.question_type == "mcq"
    assert question.metadata["section"]["purpose"] == "nhan_biet"
    assert question.metadata["section"]["kind"] is None


def test_parser_part_ii_true_false_english() -> None:
    blocks = [
        _block("Part II. True or False"),
        _block("Question 1. Consider the statements"),
        _block("a) f(x) > 0"),
        _block("b) f'(x) < 0"),
        _block("c) the graph crosses Ox"),
        _block("d) the function is increasing"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.questions) == 1
    question = parsed.questions[0]
    assert question.question_type == "true_false"
    assert question.choices == []
    assert [item.id for item in question.statements] == ["a", "b", "c", "d"]
    assert "a)" not in question.stem


def test_parser_part_ii_multiple_choice_english() -> None:
    blocks = [
        _block("Part II. Multiple Choice"),
        _block("Question 1. The derivative of x^2 is"),
        _block("A. 2x"),
        _block("B. x"),
        _block("C. 1"),
        _block("D. 0"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    question = parsed.certain_questions[0]
    assert question.question_type == "mcq"
    assert question.metadata["section"]["kind"] == "mcq"
    assert [choice.label for choice in question.choices] == ["A", "B", "C", "D"]


def test_parser_numbered_essay_sequence_without_cau() -> None:
    blocks = [
        _block("1. Cho hàm số y = f(x) xác định trên R."),
        _block("2. Tính đạo hàm của hàm số đã cho."),
        _block("3. Chứng minh rằng hàm số đồng biến."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.certain_questions] == [1, 2, 3]
    assert all(
        question.question_type == "essay" for question in parsed.certain_questions
    )
    assert all(question.choices == [] for question in parsed.certain_questions)


def test_parser_short_numbered_formula_list_is_not_questions() -> None:
    blocks = [
        _block("1. H2O"),
        _block("2. CO2"),
        _block("3. NaCl"),
        _block("4. O2"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert parsed.questions == ()


def test_parser_buoc_inside_cau_is_not_a_new_question() -> None:
    blocks = [
        _block("Câu 1. Tìm cực trị của hàm số."),
        _block("Bước 1. Tính đạo hàm."),
        _block("Bước 2. Giải f'(x) = 0."),
        _block("Bước 3. Lập bảng biến thiên."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.questions] == [1]
    question = parsed.questions[0]
    assert "Bước 1" in question.stem
    assert "Bước 2" in question.stem


def test_parser_cau_with_substatements_without_choices_is_essay() -> None:
    blocks = [
        _block("Câu 1. Cho các phát biểu sau:"),
        _block("(a) PVC là polymer."),
        _block("(b) Teflon bền hóa học."),
        _block("(c) PE được điều chế từ etilen."),
        _block("(d) PVC bị oxi hóa."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.questions) == 1
    assert parsed.ambiguous_questions == ()
    question = parsed.certain_questions[0]
    assert question.sequence == 1
    assert question.question_type == "true_false"
    assert question.choices == []
    assert question.statements[0].content.startswith("PVC là polymer")
    assert "a)" not in question.stem


def test_parser_phan_ii_dung_split_across_lines_is_true_false() -> None:
    """Chemistry PHẦN II puts 'sai' on the next line and 'trả lời từ câu' on the first."""
    blocks = [
        _block(
            "PHẦN II. Thí sinh trả lời từ câu 1 đến câu 4. "
            "Trong mỗi ý a), b), c), d) ở mỗi câu, thí sinh chọn đúng"
        ),
        _block("hoặc sai.", metadata={"mathpix_subtype": "continues_line_space"}),
        _block("Câu 1. Cho quá trình thu hồi kim loại đồng bằng điện phân."),
        _block(r"\item[-] Cân để xác định khối lượng ban đầu."),
        _block(r"\item[a)] Đồng xu được nối với cực dương."),
        _block(r"\item[b)] Giá trị của $m_{1}$ lớn hơn 2,55."),
        _block(r"\item[c)] Ở cực dương xảy ra quá trình khử."),
        _block(r"\item[d)] Giả thuyết ban đầu là đúng."),
        _block(r"\end{itemize}"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.questions) == 1
    question = parsed.questions[0]
    assert question.question_type == "true_false"
    assert question.choices == []
    assert [item.id for item in question.statements] == ["a", "b", "c", "d"]
    assert question.statements[0].content.startswith("Đồng xu")
    assert "a)" not in question.stem
    assert "hoặc sai" not in question.stem
    assert "Cân để xác định" in question.stem
    assert (question.metadata.get("section") or {}).get("kind") == "true_false"


def test_parser_lifts_inline_and_table_true_false_claims() -> None:
    blocks = [
        _block("PHẦN II. Trong mỗi ý a), b), c), d) thí sinh chọn đúng hoặc sai."),
        _block(
            "Câu 1. Cho các phát biểu sau: a) PVC là polymer. b) PE là chất dẻo. "
            "c) Cao su lưu hóa có lưu huỳnh. d) Tơ nilon là tơ thiên nhiên."
        ),
        _block("Câu 2. Cho bảng sau."),
        _block("| | Đúng | Sai |"),
        _block("| a) Ancol etylic tác dụng với Na | | |"),
        _block("| b) Phenol làm quỳ tím hóa đỏ | | |"),
        _block("| c) Anilin là bazơ yếu | | |"),
        _block("| d) Este bị thủy phân trong môi trường kiềm | | |"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.question_type for question in parsed.questions] == [
        "true_false",
        "true_false",
    ]
    first, second = parsed.questions
    assert [item.id for item in first.statements] == ["a", "b", "c", "d"]
    assert first.statements[0].content.startswith("PVC là polymer")
    assert "a)" not in first.stem
    assert "Cho các phát biểu sau" in first.stem
    assert [item.id for item in second.statements] == ["a", "b", "c", "d"]
    assert second.statements[1].content.startswith("Phenol")
    assert "Đúng" not in second.statements[0].content


def test_parser_essay_subtasks_are_not_copied_into_choices() -> None:
    blocks = [
        _block("Câu 13. Cho hàm số y = f(x)."),
        _block("a) Tìm tập xác định."),
        _block("b) Tính đạo hàm."),
        _block("c) Khảo sát sự biến thiên."),
        _block("d) Vẽ đồ thị."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    question = parsed.certain_questions[0]
    assert question.question_type == "essay"
    assert question.choices == []
    assert "a) Tìm tập xác định." in question.stem
    assert "d) Vẽ đồ thị." in question.stem


def test_parser_result_json_phan_ii_cau_1_to_4_are_essay() -> None:
    """Câu 13–16 on the paper = PHẦN II Câu 1–4 in result.json.

    a)–d) are đúng/sai claims, not answer choices and not essay sub-tasks.
    """
    blocks = [
        _block(
            "PHẦN II. Câu trắc nghiệm đúng sai. Thí sinh trà lời từ câu 1 đến câu 4. "
            "Trong mỗi ý a), b), c),"
        ),
        _block("d) ở mỗi câu, thí sinh chọn đúng hoặc sai."),
        _block(
            "Câu 1. Một trung tâm y tế được cấp một lô 10000 liều vắc-xin viêm não "
            "Nhật Bản đề tiêm cho người dân trong vòng 30 ngày. Gọi $M(t)$ là số liều "
            "vắc-xin còn lại chưa sử dụng sau $t$ ngày, với $0 \\leq t \\leq 30$. Sau "
            "đúng 30 ngày, trung tâm còn lại 280 liều vắc-xin để dự phòng. Qua thống kê, "
            "tốc độ tiêm chủng tại thời điềm $t$ tỉ lệ thuận với bình phương thời gian "
            "còn lại, tức là $-M^{\\prime}(t)=k(30-t)^{2}, k>0$."
        ),
        _block("a) Hàm số $M(t)$ có dạng $M(t)=\\frac{k}{3}(30-t)^{3}+C$."),
        _block("b) $k=1,08$."),
        _block("c) Sau 20 ngày, trung tâm còn lại 460 liều vắc-xin chưa sử dụng."),
        _block(
            "d) Tốc độ tiêm chủng trung bình trong 15 ngày đầu tiên là 567 liều/ngày."
        ),
        _block(
            "Câu 2. Lớp 12/1 có 25 bạn nam và 10 bạn nữ; lớp 12/2 có 20 bạn nam và "
            "15 bạn nữ. Đề chuần bị cho buổi sinh hoạt giao lưu với đơn vị kết nghĩa, "
            "Đoàn trường chọn ngẫu nhiên từ hai lớp trên mỗi lớp 2 học sinh. Sau khi "
            "nhóm 4 bạn đã tập hợp, cả nhóm bầu ngẫu nhiên một bạn trong số đó làm "
            "nhóm trưởng."
        ),
        _block(
            "a) Biết rằng nhóm trưởng là học sinh lớp 12/1, xác suất đề bạn đó là nữ "
            "bằng $\\frac{3}{7}$."
        ),
        _block(
            "b) Xác suất để bạn nhóm trưởng được bầu là một bạn nữ bằng $\\frac{5}{14}$."
        ),
        _block(
            "c) Biết rằng nhóm trưởng là một bạn nữ, xác suất để bạn đó đến từ lớp "
            "12/1 bằng $\\frac{2}{5}$."
        ),
        _block(
            "d) Biết rằng nhóm trưởng là một bạn nữ, xác suất đề ba bạn còn lại đều "
            "là nam bằng $\\frac{550}{2023}$."
        ),
        _block(
            "Câu 3. Trong không gian với hệ trục tọa độ $O x y z$, đơn vị trên mỗi "
            "trục tương ứng với 100 m. Một trạm kiểm soát ven biển có vùng nhận diện "
            "tín hiệu là một khối cầu bán kính 800 m , tâm của trạm đặt tại "
            "$I(1 ; 2 ; 1,2)$. Vào lúc 8 giờ 00 phút sáng, một tàu đánh cá di chuyển "
            "thẳng đều từ vị trí $A(16 ;-13 ; 0)$ đến vị trí $B(-14 ; 17 ; 0)$ và đến "
            "nơi lúc 8 giờ 30 phút sáng cùng ngày."
        ),
        _block(
            "a) Phương trình mặt cầu ranh giới vùng tín hiệu là "
            "$(x-1)^{2}+(y-2)^{2}+(z-1,2)^{2}=640000$."
        ),
        _block(
            "b) Tại thời điểm 8 giờ 10 phút sáng, tàu nằm trong vùng nhận diện tín "
            "hiệu của trạm."
        ),
        _block("c) Vào lúc 8 giờ 20 phút, tàu ở vị trí gần trạm kiểm soát nhất."),
        _block(
            "d) Khoảng thời gian tàu nằm trong vùng nhận diện tín hiệu của trạm "
            "không quá 12 phút."
        ),
        _block(
            "Câu 4. Cho hàm số $y=\\frac{x+2}{x-1}$ có đồ thị $(C)$ và điểm $A(2 ;-3)$."
        ),
        _block("a) Hàm số đã cho nghịch biến trên $\\mathbb{R}$."),
        _block("b) Đồ thị $(C)$ có tâm đối xứng là điểm $I(1 ; 1)$."),
        _block(
            "c) Tiếp tuyến của đồ thị $(C)$ tại giao điềm của $(C)$ và trục tung "
            "không đi qua điểm $A$."
        ),
        _block(
            "d) Gọi $\\Delta$ là đường thẳng thay đổi nhưng luôn đi qua tâm đối xứng "
            "của $(C)$ và cắt $(C)$ tại hai điểm $M, N$. Diện tích nhỏ nhất của tam "
            "giác $A M N$ bằng $4 \\sqrt{3}$ (đvdt)."
        ),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    questions = parsed.questions
    assert [question.sequence for question in questions] == [1, 2, 3, 4]
    assert parsed.ambiguous_questions == ()
    for question in questions:
        assert question.question_type == "true_false"
        assert question.choices == []
        assert [item.id for item in question.statements] == ["a", "b", "c", "d"]
        assert "a)" not in question.stem
    assert "10000 liều vắc-xin" in questions[0].stem
    assert "Hàm số $M(t)$ có dạng" in questions[0].statements[0].content
    assert "567 liều/ngày" in questions[0].statements[3].content
    assert "nhóm trưởng" in questions[1].stem
    assert "550" in questions[1].statements[3].content
    assert "khối cầu bán kính 800 m" in questions[2].stem
    assert "không quá 12 phút" in questions[2].statements[3].content
    assert "y=\\frac{x+2}{x-1}" in questions[3].stem
    assert "4 \\sqrt{3}" in questions[3].statements[3].content
    joined = " ".join(
        choice.content for question in questions for choice in question.choices
    )
    assert "Hàm số $M(t)$ có dạng" not in joined
    assert "nghịch biến" not in joined


def test_parser_cau_substatements_then_choices_is_one_mcq() -> None:
    blocks = [
        _block("Câu 1. Cho các phát biểu sau:"),
        _block("(a) PVC là polymer."),
        _block("(b) Teflon bền hóa học."),
        _block("(c) PE được điều chế từ etilen."),
        _block("(d) PVC bị oxi hóa."),
        _block("Các phát biểu đúng là"),
        _block("A. (a), (b), (c)."),
        _block("B. (a), (b), (d)."),
        _block("C. (a), (c), (d)."),
        _block("D. (b), (c), (d)."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.certain_questions) == 1
    question = parsed.certain_questions[0]
    assert question.question_type == "mcq"
    assert "a) PVC là polymer." in question.stem
    assert [choice.label for choice in question.choices] == ["A", "B", "C", "D"]
    assert "(a), (b), (c)." in question.choices[0].content


def test_parser_letter_heading_van_dung_is_not_choice_a() -> None:
    blocks = [
        _block("A. VẬN DỤNG"),
        _block("1. Cho hàm số y = f(x). Giá trị cực đại bằng:"),
        _block("A. 1"),
        _block("B. 2"),
        _block("C. 3"),
        _block("D. 4"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.certain_questions) == 1
    question = parsed.certain_questions[0]
    assert question.sequence == 1
    assert question.question_type == "mcq"
    assert [choice.label for choice in question.choices] == ["A", "B", "C", "D"]
    assert question.choices[0].content.strip() == "1"
    assert question.metadata["section"]["purpose"] == "van_dung"


def test_parser_numbered_mcq_without_cau() -> None:
    blocks = [
        _block("1. Cho hàm số y = f(x). Giá trị cực đại bằng:"),
        _block("A. 1"),
        _block("B. 2"),
        _block("C. 3"),
        _block("D. 4"),
        _block("2. Tính đạo hàm của x^2."),
        _block("A. 2x"),
        _block("B. x"),
        _block("C. 1"),
        _block("D. 0"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.certain_questions] == [1, 2]
    assert all(question.question_type == "mcq" for question in parsed.certain_questions)


def test_parser_keeps_same_sequence_across_sections_in_document_order() -> None:
    blocks = [
        _block("PHẦN I. TRẮC NGHIỆM"),
        _block("Câu 1. Cho hàm số y = f(x). Giá trị cực đại bằng:"),
        _block("A. 1"),
        _block("B. 2"),
        _block("C. 3"),
        _block("D. 4"),
        _block("PHẦN II. ĐÚNG SAI"),
        _block("Câu 1. Xét các mệnh đề sau"),
        _block("a) f(x) > 0"),
        _block("b) f'(x) < 0"),
        _block("c) đồ thị cắt Ox"),
        _block("d) hàm số đồng biến"),
        _block("PHẦN III. TỰ LUẬN"),
        _block("Câu 1. Chứng minh rằng hàm số đạt cực trị tại x = 1."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.questions] == [1, 1, 1]
    labels = [
        str((question.metadata.get("section") or {}).get("label", "")).upper()
        for question in parsed.questions
    ]
    assert "I" in labels[0]
    assert "II" in labels[1]
    assert "III" in labels[2]
    assert all(
        "duplicate_sequence" not in (question.metadata.get("ambiguous_reasons") or [])
        for question in parsed.questions
    )


def test_parser_normalizes_item_a_paren_true_false_in_stem() -> None:
    blocks = [
        _block("PHẦN II. ĐÚNG SAI"),
        _block("Câu 1. Một trung tâm y tế ghi nhận số ca bệnh."),
        _block(
            r"\begin{itemize} "
            r"\item[a)] Hàm số M(t) đồng biến. "
            r"\item[b)] k=1,08. "
            r"\item[c)] Sau 20 ngày. "
            r"\item[d)] Tốc độ tăng. "
            r"\end{itemize}"
        ),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.questions) == 1
    question = parsed.questions[0]
    assert "\\item" not in question.stem
    assert "\\begin{itemize}" not in question.stem
    assert "\\end{itemize}" not in question.stem
    assert [item.id for item in question.statements] == ["a", "b", "c", "d"]
    assert "Hàm số M(t) đồng biến." in question.statements[0].content
    assert "k=1,08." in question.statements[1].content
    assert "Sau 20 ngày." in question.statements[2].content
    assert "a)" not in question.stem
    assert question.choices == []
    assert question.question_type == "true_false"


def test_parser_item_dash_stays_bullet_in_essay_stem() -> None:
    blocks = [
        _block("PHẦN III. TỰ LUẬN"),
        _block("Câu 1. Cho hàm số."),
        _block(r"\item[-] Khi $10 \leq t \leq 20$."),
        _block(r"\item[-] Khi $2 \leq t < 10$."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.questions) == 1
    question = parsed.questions[0]
    assert question.question_type == "essay"
    assert question.choices == []
    assert "\\item" not in question.stem
    assert "- Khi $10 \\leq t \\leq 20$." in question.stem
    assert "- Khi $2 \\leq t < 10$." in question.stem


def test_parser_drops_empty_unparsed_stem() -> None:
    blocks = [
        _block("Câu 1. Cho hàm số y = f(x). Giá trị cực đại bằng:"),
        _block("A. 1"),
        _block("B. 2"),
        _block("C. 3"),
        _block("D. 4"),
        _block("Câu 6."),
        _block("Câu 7. Tính đạo hàm"),
        _block("A. 2x"),
        _block("B. x"),
        _block("C. 1"),
        _block("D. 0"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    stems = [question.stem for question in parsed.questions]
    assert "[unparsed stem]" not in stems
    assert [question.sequence for question in parsed.questions] == [1, 7]


def test_parser_drops_section_instructions_and_footer() -> None:
    blocks = [
        _block("PHẦN I"),
        _block("Mỗi câu hỏi thí sinh chỉ chọn một phương án."),
        _block("Câu 1. Cho hàm số y = f(x). Giá trị cực đại bằng:"),
        _block("A. 1"),
        _block("B. 2"),
        _block("C. 3"),
        _block("D. 4"),
        _block("PHẦN II"),
        _block("Trong mỗi ý a), b), c), d) ở mỗi câu, thí sinh chọn đúng hoặc sai."),
        _block("Câu 1. Sóng điện từ được ứng dụng nhiều."),
        _block("a) Sóng điện từ là sóng ngang."),
        _block("b) Không thể tạo ra hiện tượng giao thoa."),
        _block("c) Cảm ứng từ có hướng nam - bắc."),
        _block("d) Điện trường và cảm ứng từ ngược pha."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    stems = " ".join(question.stem for question in parsed.questions)
    assert "chỉ chọn một phương án" not in stems
    assert "Trong mỗi ý a)" not in stems
    assert [question.sequence for question in parsed.questions] == [1, 1]
    first, second = parsed.questions
    assert first.question_type == "mcq"
    assert second.question_type == "true_false"
    assert second.choices == []
    assert second.statements[0].content.startswith("Sóng điện từ là sóng ngang")
    assert "a)" not in second.stem
    assert (second.metadata.get("section") or {}).get("kind") == "true_false"


def test_parser_latex_section_starts_phan_iii() -> None:
    blocks = [
        _block("PHẦN II"),
        _block("Câu 1. Sóng điện từ được ứng dụng nhiều."),
        _block("a) Sóng điện từ là sóng ngang."),
        _block("b) Không thể tạo ra hiện tượng giao thoa."),
        _block("c) Cảm ứng từ có hướng nam - bắc."),
        _block("d) Điện trường và cảm ứng từ ngược pha."),
        _block(r"\section*{PHẦN III. Thí sinh trả lời từ câu 1 đến câu 6}"),
        _block("Câu 1. Suất điện động cảm ứng trong khung dây là x. Tìm x."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.questions] == [1, 1]
    labels = [
        str((question.metadata.get("section") or {}).get("label", "")).upper()
        for question in parsed.questions
    ]
    assert "II" in labels[0]
    assert "III" in labels[1]
    assert "Thí sinh trả lời" not in parsed.questions[0].stem
    assert parsed.questions[1].question_type == "essay"
    assert parsed.ambiguous_questions == ()


def test_parser_shared_context_is_not_a_question() -> None:
    blocks = [
        _block(r"\section*{PHẦN III. Thí sinh trả lời từ câu 1 đến câu 2}"),
        _block("Sử dụng các thông tin sau cho câu 1 và câu 2."),
        _block(
            "Một khung dây dẫn phẳng, kín có diện tích $2,67 \\cdot 10^{-4} m^{2}$."
        ),
        _block(
            "Câu 1. Suất điện động cảm ứng trong khung dây là $x \\cdot 10^{-3}$ V. Tìm x."
        ),
        _block(
            "Câu 2. Biết điện trở của khung dây là $0,230 \\Omega$. Tìm nhiệt lượng. "
            "Sử dụng các thông tin sau cho câu 3 và câu 4."
        ),
        _block("Khí $CO_2$ thu được là $0,550$ kg."),
        _block(
            "Câu 3. Áp suất của khí $CH_4$ trong bình là $x \\cdot 10^{5}$ Pa. Tìm x."
        ),
        _block("HẾT"),
        _block("- Thí sinh không được sử dụng tài liệu."),
        _block("- Cán bộ coi thi không giải thích gì thêm."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.questions] == [1, 2, 3]
    stems = [question.stem for question in parsed.questions]
    assert all("Sử dụng các thông tin sau" not in stem for stem in stems)
    assert all("HẾT" not in stem for stem in stems)
    assert all("không được sử dụng tài liệu" not in stem for stem in stems)
    assert "khung dây dẫn phẳng" in stems[0]
    assert "khung dây dẫn phẳng" in stems[1]
    assert "0,550" in stems[2]
    assert parsed.questions[0].question_type == "essay"
    assert parsed.ambiguous_questions == ()


def test_parser_shared_table_for_questions_17_and_18() -> None:
    table = (
        r"\begin{tabular}[t]{|c|c|}"
        r"\hline thế điện cực chuẩn & $E^\circ$ \\ \hline"
        r"$\mathrm{Zn}^{2+}/\mathrm{Zn}$ & $-0,76$ \\ \hline"
        r"\end{tabular}"
    )
    blocks = [
        _block("PHẦN I"),
        _block(
            "Sử dụng thông tin ở bảng dưới đây để trả lời các câu 17 – 18: "
            "Cho bảng giá trị thế điện cực chuẩn của một số hệ oxi hóa khử:"
        ),
        _block(table),
        _block("Câu 17. Pin điện hóa có suất điện động lớn nhất là:"),
        _block("A. Zn–Cu"),
        _block("B. Fe–Cu"),
        _block("C. Ag–Cu"),
        _block("D. Al–Cu"),
        _block("Câu 18. Kim loại nào dễ bị oxi hóa nhất?"),
        _block("A. Zn"),
        _block("B. Fe"),
        _block("C. Cu"),
        _block("D. Ag"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.questions] == [17, 18]
    assert parsed.ambiguous_questions == ()
    first, second = parsed.questions
    assert first.question_type == "mcq"
    assert second.question_type == "mcq"
    assert [choice.label for choice in first.choices] == ["A", "B", "C", "D"]
    assert [choice.label for choice in second.choices] == ["A", "B", "C", "D"]
    assert all(question.question_type != "essay" for question in parsed.questions)
    assert "thế điện cực" in first.stem
    assert "thế điện cực" in second.stem
    assert r"\begin{tabular}" in first.stem
    assert r"\begin{tabular}" in second.stem
    assert "Sử dụng thông tin" not in first.stem
    assert "Sử dụng thông tin" not in second.stem
    assert "trả lời các câu 17" not in first.stem
    assert "trả lời các câu 17" not in second.stem
    assert "Cho bảng giá trị thế điện cực" in first.stem


def test_parser_does_not_split_hyphen_shared_question_range() -> None:
    blocks = [
        _block(
            "Sử dụng thông tin ở bảng dưới đây để trả lời các câu 17-18: "
            "Cho bảng giá trị thế điện cực chuẩn."
        ),
        _block("Câu 17. Pin điện hóa nào đúng?"),
        _block("A. Zn–Cu"),
        _block("B. Fe–Cu"),
        _block("C. Ag–Cu"),
        _block("D. Al–Cu"),
        _block("Câu 18. Kim loại nào dễ bị oxi hóa nhất?"),
        _block("A. Zn"),
        _block("B. Fe"),
        _block("C. Cu"),
        _block("D. Ag"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.questions] == [17, 18]
    assert all(
        not question.stem.lstrip().startswith("18:") for question in parsed.questions
    )
    assert all(
        "Sử dụng thông tin" not in question.stem for question in parsed.questions
    )
    assert "thế điện cực" in parsed.questions[0].stem
    assert "thế điện cực" in parsed.questions[1].stem


def test_parser_does_not_treat_question_citing_earlier_item_as_shared() -> None:
    blocks = [
        _block("Câu 5. Dựa vào thông tin ở câu 1, hãy xác định giá trị của x:"),
        _block("A. 1"),
        _block("B. 2"),
        _block("C. 3"),
        _block("D. 4"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert [question.sequence for question in parsed.questions] == [5]
    question = parsed.questions[0]
    assert question.question_type == "mcq"
    assert [choice.label for choice in question.choices] == ["A", "B", "C", "D"]
    assert "Dựa vào thông tin ở câu 1" in question.stem
    assert parsed.ambiguous_questions == ()
