"""Unit tests for Mathpix-aware LaTeX well-formedness helpers."""

from app.schemas.exam_imports import BlockType, Candidate, DocumentBlock
from app.services.exam_import.latex_wellformedness import (
    is_latex_well_formed,
    is_layout_only_fragment,
)
from app.services.exam_import.post_validation_rules import PostValidationLatexRule
from app.services.exam_import.risk_rules import UnbalancedLatexRule


def test_allows_mathpix_itemize_fragments() -> None:
    samples = [
        r"\begin{itemize} \item[a)] $B A+B C=B O+O D$.",
        r"\item[b)] $O B$ không cùng phương với $B D$.",
        r"\item[c)] $|B A+B C|=5$.",
        r"d) $O A=\frac{-1}{2} A C$. \end{itemize}",
        r"\begin{itemize} \item[a)] Tìm tọa độ của vectơ $x=A B+u$.",
        r"\item[b)] Tìm tọa độ điểm C nằm trên trục hoành sao cho tam giác ABC vuông tại $A$. \end{itemize}",
    ]
    for sample in samples:
        assert is_latex_well_formed(sample), sample
        assert not is_layout_only_fragment(sample) or is_latex_well_formed(sample)


def test_allows_tabular_stem_and_markdown_image() -> None:
    stem = (
        r"Trong mặt phẳng $O x y$, cho vectơ $a$ được biểu diễn như hình vẽ. "
        r"![](https://cdn.mathpix.com/cropped/c84c3ddc-ae77-4505-99b1-957f82805966-1.jpg"
        r"?height=370&width=418&top_left_y=1412&top_left_x=843) "
        r"Tọa độ của vectơ ${ }^{a}$ là: c) (3;3)."
    )
    assert is_latex_well_formed(stem)

    tabular = (
        r"Số liệu ... \begin{tabular}[t]{|l|l|} \hline Vùng & Thu nhập \\ \hline "
        r"Đồng bằng sông Hồng & 6,2 \\ \hline \end{tabular} "
        r"a) ... c) Thu nhập trung bình là ${ }^{4,7}$ triệu đồng/tháng."
    )
    assert is_latex_well_formed(tabular)


def test_allows_vietnamese_parentheses_and_score_headers() -> None:
    assert is_latex_well_formed(
        r"(( 1,0 điểm) Trong mặt phẳng tọa độ Oxy, cho $A(2 ; 3)$."
    )
    assert is_latex_well_formed(r"0,5 điểm) Cho tam giác $A B C$ biết góc $B=30^{0}$.")
    assert is_latex_well_formed(r"$\mathrm{mm})$ : $120 ; 150 ; 180 ; 200 ; 250$")


def test_allows_half_open_intervals_and_grouped_frequency_tables() -> None:
    assert is_latex_well_formed(r"$D=(-\infty ; 1]$.")
    assert is_latex_well_formed(r"$D=(0 ; 1]$.")
    assert is_latex_well_formed(r"$D=[0 ; 1]$.")
    stem = (
        r"Thư viện ghi lại số giờ đọc sách. "
        r"\begin{tabular}[t]{|l|l|l|l|l|l|} "
        r"\hline Nhóm giờ & [0;1) & [1;2) & [2;3) & [3;4) & [4;5) \\ "
        r"\hline Số sinh viên & 0 & 15 & 20 & 9 & 6 \\ "
        r"\hline \end{tabular} Khoảng biến thiên bằng"
    )
    assert is_latex_well_formed(stem)


def test_still_flags_real_math_errors() -> None:
    assert not is_latex_well_formed(r"\frac{a")
    assert not is_latex_well_formed(r"C. \sqrt{x + 1")
    assert not is_latex_well_formed(r"Hệ \\begin{cases} x + y = 1")
    assert not is_latex_well_formed(r"$x + 1")


def test_unbalanced_rule_skips_itemize_candidate() -> None:
    rule = UnbalancedLatexRule()
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text=r"\item[a)] $B A+B C=5$",
        candidates=[
            Candidate(source="mathpix", value=r"\item[a)] $B A+B C=5$", confidence=0.9),
        ],
    )
    assert rule.evaluate_block(block) == []


def test_post_validation_rule_allows_mathpix_stem() -> None:
    rule = PostValidationLatexRule()
    stem = (
        r"Cho hình chữ nhật $A B C D$ biết $A B=4, A D=3$. "
        r"a) $B A+B C=B O+O D$. b) $O B$ không cùng phương với $B D$."
    )
    assert rule.is_latex_well_formed(stem)
