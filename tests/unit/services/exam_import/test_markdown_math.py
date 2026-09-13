"""Unit tests for KaTeX-ready Markdown math helpers."""

from app.services.exam_import.markdown_math import (
    first_markdown_image_filename,
    markdown_image,
    markdown_tables_from_mmd,
    needs_stem_newline,
    normalize_math_delimiters,
    normalize_math_delimiters_outside_tables,
    normalize_mathpix_list_markup,
    splice_mmd_tables_into_text,
    wrap_undelimited_formula,
)


def test_normalize_converts_inline_and_display_tex_delimiters() -> None:
    text = r"Cho hàm số \(y=f(x)\) và \[x^2\]."
    assert normalize_math_delimiters(text) == "Cho hàm số $y=f(x)$ và $$x^2$$."


def test_normalize_leaves_dollar_delimiters() -> None:
    text = r"Cho $y=f(x)$ và $\overrightarrow{AG}$."
    assert normalize_math_delimiters(text) == text


def test_wrap_formula_adds_dollars_when_missing() -> None:
    assert wrap_undelimited_formula("x^2") == "$x^2$"
    assert wrap_undelimited_formula("$x^2$") == "$x^2$"
    assert wrap_undelimited_formula(r"\(x^2\)") == "$x^2$"


def test_markdown_image_and_first_filename() -> None:
    assert markdown_image("fig_001.png") == "![](fig_001.png)"
    stem = "Câu 2. ![đồ thị](./images/3cc88786.jpg) tiếp"
    assert first_markdown_image_filename(stem) == "3cc88786.jpg"


def test_needs_stem_newline_for_tables_and_images() -> None:
    assert needs_stem_newline("| A | B |\n| --- | --- |")
    assert needs_stem_newline("![](fig_001.png)")
    assert needs_stem_newline("a) Hàm số M(t)")
    assert needs_stem_newline("- Khi 10 ≤ t ≤ 20")
    assert not needs_stem_newline("Cho hàm số $y=f(x)$")


def test_normalize_mathpix_list_markup_item_a_paren_and_bullets() -> None:
    raw = (
        r"Một trung tâm y tế."
        r"\begin{itemize}"
        r"\item[a)] Hàm số M(t). "
        r"\item[b)] k=1,08. "
        r"\item[-] Khi 10 ≤ t ≤ 20."
        r"\end{itemize}"
    )
    cleaned = normalize_mathpix_list_markup(raw)
    assert "\\item" not in cleaned
    assert "itemize" not in cleaned.lower()
    assert "a) Hàm số M(t)." in cleaned
    assert "b) k=1,08." in cleaned
    assert "- Khi 10 ≤ t ≤ 20." in cleaned


def test_markdown_tables_from_mmd_copy_cells_verbatim() -> None:
    mmd = (
        "Câu 1\n\n"
        "| Thời gian (phút) | [0;15) |\n"
        "| :--- | :--- |\n"
        "| Số người | 8 |\n"
        "\n"
        "Câu 2\n"
    )
    tables = markdown_tables_from_mmd(mmd)
    assert tables == [
        "| Thời gian (phút) | [0;15) |\n| :--- | :--- |\n| Số người | 8 |"
    ]


def test_markdown_tables_from_mmd_preserve_smiles_latex_and_br() -> None:
    mmd = (
        "| Hợp chất | Cấu trúc | Công thức |\n"
        "| :--- | :--- | :--- |\n"
        "| Pyrrole | <smiles>c1cc[nH]c1</smiles> | $C_4H_5N$<br>hetero |\n"
    )
    tables = markdown_tables_from_mmd(mmd)
    assert len(tables) == 1
    assert "<smiles>c1cc[nH]c1</smiles>" in tables[0]
    assert "[nH]" in tables[0]
    assert "$C_4H_5N$" in tables[0]
    assert "<br>" in tables[0]


def test_normalize_math_delimiters_skips_gfm_table_rows() -> None:
    text = (
        r"Cho hàm số \(y=f(x)\)" + "\n"
        r"| Công thức | \(x^2\) |" + "\n"
        "| :--- | :--- |\n"
        "| SMILES | <smiles>c1cc[nH]c1</smiles> |\n"
    )
    converted = normalize_math_delimiters_outside_tables(text)
    assert converted.startswith("Cho hàm số $y=f(x)$")
    assert r"| Công thức | \(x^2\) |" in converted
    assert "<smiles>c1cc[nH]c1</smiles>" in converted
    assert "[nH]" in converted


def test_splice_mmd_tables_replaces_tabular_in_place() -> None:
    gfm = "| Thời gian (phút) | [0;15) |\n| :--- | :--- |\n| Số người | 8 |"
    latex = (
        r"\begin{tabular}[t]{|l|l|} \hline Thời gian (phút) & [0;15) \\ "
        r"\hline Số người & 8 \\ \hline \end{tabular}"
    )
    mixed = f"Câu 1. Bảng sau: {latex} Mốt thuộc nhóm nào?"
    spliced, used = splice_mmd_tables_into_text(mixed, [gfm], 0)
    assert used == 1
    assert "Câu 1. Bảng sau:" in spliced
    assert gfm in spliced
    assert "Mốt thuộc nhóm nào?" in spliced
    assert "\\begin{tabular}" not in spliced
