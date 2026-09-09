"""Unit tests for the deterministic Vietnamese exam question parser."""

from uuid import uuid4

from app.schemas.exam_imports import BlockType, Candidate, DocumentBlock
from app.services.exam_import.question_parser import DeterministicQuestionParser


def _block(text: str, *, page: int = 1, kind: BlockType = BlockType.TEXT, confidence: float | None = 0.9) -> DocumentBlock:
    candidates = []
    if confidence is not None:
        candidates = [Candidate(source="mathpix", value=text or "[block]", confidence=confidence)]
    return DocumentBlock(
        block_id=uuid4(),
        page_number=page,
        block_type=kind,
        text=text,
        candidates=candidates,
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
    assert [choice.label for choice in first.choices] == ["A", "B", "C", "D"]
    assert second.sequence == 2


def test_parser_keeps_true_false_as_one_question() -> None:
    blocks = [
        _block("PHẦN II"),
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
    assert [choice.label for choice in question.choices] == ["a", "b", "c", "d"]


def test_parser_essay_has_no_choices() -> None:
    blocks = [
        _block("PHẦN III"),
        _block("Câu 1. Chứng minh rằng hàm số đạt cực trị tại x = 1."),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert len(parsed.certain_questions) == 1
    assert parsed.certain_questions[0].choices == []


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
    pages = {block.page_number for block in blocks if block.block_id in question.source_block_ids}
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


def test_parser_marks_incomplete_mcq_ambiguous() -> None:
    blocks = [
        _block("Câu 1. Chọn đáp án đúng"),
        _block("A. 1"),
        _block("B. 2"),
    ]
    parsed = DeterministicQuestionParser().parse(blocks)
    assert parsed.certain_questions == ()
    assert parsed.ambiguous_questions[0].metadata["ambiguous"] is True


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
            r"\item[C.] $y=x^3$ "
            r"\item[D.] $y=\sin x$ "
            r"\end{itemize}",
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
