"""Write hidden figure data first, then keep the student stem free of that data."""

from __future__ import annotations

import re
from collections.abc import Sequence
from functools import lru_cache

from pydantic import BaseModel, Field, create_model

from app.schemas.assignment_generation import (
    Difficulty,
    EssayDraft,
    FigureSourceDraft,
    GeneratedEssay,
    GeneratedMcq,
    GeneratedTrueFalse,
    McqDraft,
    McqDraftWithSolution,
    QuestionBlueprint,
    QuestionKind,
    TrueFalseDraft,
    TrueFalseDraftWithSolution,
    VerificationStatus,
    VisualRole,
)
from app.schemas.stem_visual import FinalQuestionSnapshot
from app.services.assignment_generation.context_builder import GenerationContext
from app.services.assignment_generation.curriculum.profile import grade_profile
from app.services.assignment_generation.figures.catalog import FigureFamily
from app.services.assignment_generation.figures.example_ir import example_ir_text
from app.services.assignment_generation.figures.levels import (
    figure_level_rule,
    level_target,
    question_level_rule,
)
from app.services.assignment_generation.generators import StructuredLLM
from app.services.figure_ir.check import invented, problems
from app.services.figure_ir.codec import encode, summary_of
from app.services.figure_ir.models import FAMILY_MODELS, FigureIR
from app.services.stem_visual.need_assessor import references_provided_visual
from app.services.stem_visual.problem_extractor import RuleBasedProblemExtractor
from app.services.stem_visual.problem_validator import DefaultProblemValidator
from app.services.stem_visual.templates.plane_construction import (
    construction_measurements,
    figure_point_names,
    parse_plane_construction_evidence,
)

FIGURE_DATA_MARKER = (
    "\nDữ kiện trong hình (học sinh chỉ thấy hình vẽ; lời giải phải đọc dữ kiện từ hình, "
    "không chép lại công thức hay số liệu này): "
)

_FIGURE_SYSTEM = """You write the data of ONE figure for a Vietnamese high-school math item.
Return figure_source: one or two short Vietnamese sentences that fully define the figure,
in exactly the same shape as the example (same keywords, explicit numbers, formulas in plain text).
Change the numbers. Do not write a question, a solution, or any instruction to the student.
Do not use $ signs or LaTeX commands."""

# Families drawn from a structured description: the wording need not match a template, so
# a hard figure may add the auxiliary points and objects its level asks for.
_DESCRIBED_FIGURE_SYSTEM = """You write the data of ONE figure for a Vietnamese high-school math item.
Return figure_source: short Vietnamese sentences that fully define the figure, in the style of
the example (explicit numbers, formulas in plain text), with your own configuration and numbers.
Add the auxiliary points, objects or sections the level asks for, and describe the same figure
in figure_ir. Do not write a question, a solution, or any instruction to the student.
Do not use $ signs or LaTeX commands."""


_CONSTRUCTION_SYSTEM = """You write the data of ONE plane-geometry figure for a Vietnamese math item.
Return figure_source: construction sentences only, in the exact grammar below.
Do not write a question, a solution, or any instruction to the student.

{guide}"""


def _difficulty_rules(blueprint: QuestionBlueprint, grade: int | None = None) -> str:
    """How rich a plane construction and its question must be at this level.

    The number of construction sentences and element kinds comes from ``figures.levels``,
    the same numbers the complexity gate checks.
    """
    level = blueprint.difficulty
    target = level_target("plane_geometry", level, grade)
    if level == Difficulty.VERY_HARD and target:
        return (
            f"Mức độ vận dụng cao (bài hình khó nhất của {grade_profile(grade).exam}): "
            f"figure_source có ít nhất {target.steps} câu dựng và ít nhất {target.kinds} loại yếu "
            "tố khác nhau (tiếp tuyến, cát tuyến, giao điểm thứ hai với đường tròn, đường cao/hình "
            "chiếu, đường kính, đường tròn phụ, song song, phân giác). Câu hỏi phải nối ít nhất ba "
            "bước suy luận (ví dụ: chứng minh tứ giác nội tiếp, suy ra hai góc bằng nhau, dùng tam "
            "giác đồng dạng để lập hệ thức rồi tính), không theo một mẫu quen thuộc, và hỏi một đại "
            "lượng có đáp án số duy nhất tính được từ số liệu trên hình."
        )
    if level == Difficulty.HARD and target:
        return (
            f"Mức độ cao: figure_source có ít nhất {target.steps} câu dựng, thuộc ít nhất "
            f"{target.kinds} loại yếu tố (ví dụ tiếp tuyến, cát tuyến, chân đường vuông góc, giao "
            "điểm, trung điểm, đường tròn phụ). Câu hỏi phải nối ít nhất hai bước suy luận (ví dụ: "
            "chứng minh tứ giác nội tiếp/tam giác đồng dạng rồi dùng hệ thức để tính), và hỏi một "
            "đại lượng có đáp án số duy nhất (độ dài, số đo góc, diện tích, tỉ số) tính được từ số "
            "liệu trên hình."
        )
    if level == Difficulty.MEDIUM and target:
        return (
            f"Mức độ thông hiểu: figure_source có ít nhất {target.steps} câu dựng; câu hỏi cần một "
            "bước suy luận trước khi tính (ví dụ dùng tính chất tiếp tuyến rồi Pythagore)."
        )
    return "Mức độ nhận biết: figure_source có 2-3 câu dựng; câu hỏi đọc một tính chất từ hình."


ROUND_SOLID_STATEMENT_RULE = (
    "Vật thể ghép từ khối tròn: figureSource và đề phải nêu ĐỦ mọi khối có trong vật (trụ, nón, "
    "cầu/nửa cầu, vành trụ) và nói rõ chiều đặt (khối nào ở trên, khối nào ở dưới; với phễu ghi "
    '"phần dưới là hình nón, đỉnh chúc xuống dưới"). Nói rõ vị trí ghép ("mép trên của vành trùng '
    'với miệng phễu", "đặt ở chân tháp") để chỉ có một cách hiểu. Khi hỏi diện tích cần sơn hoặc '
    "phủ, liệt kê rõ mặt nào được tính và mặt nào không (mặt đáy, mặt hình vành khăn của vành, "
    "phần thân bị vành che, mặt tiếp giáp giữa các khối) để chỉ có một đáp án. Bài nung chảy/đúc "
    "lại: figureSource nêu cả khối ban đầu và khối đúc thành (khối ban đầu viết trước), nói rõ khối "
    "đúc thành là khối đặc hay vỏ rỗng (nếu rỗng thì cho độ dày) và thể tích được giữ nguyên; vành "
    "trang trí cho rõ bán kính trong, bán kính ngoài hoặc chỉ là đường tròn (tính theo chu vi)."
)


# Figures other than plane constructions: how the item grows with its level. The figure keeps
# the template's sentence shape (it must still be drawn); the extra work goes into the question.
_FAMILY_LEVEL_RULES: dict[str, dict[str, str]] = {
    "function_graph": {
        "very_hard": (
            "Vận dụng cao: từ đồ thị suy ra thông tin ẩn rồi kết hợp nhiều bước, ví dụ số nghiệm của "
            "f(|x|) = m hoặc f(f(x)) = 0, cực trị/đơn điệu của g(x) = f(u(x)), giá trị tham số m để "
            "phương trình/bất phương trình có nghiệm thỏa điều kiện; với parabol lớp 10: dấu a, b, c, "
            "bài toán thực tế (cổng parabol, quỹ đạo) cần lập hàm rồi tìm giá trị lớn nhất."
        ),
        "hard": (
            "Vận dụng: câu hỏi cần ít nhất hai bước suy luận từ đồ thị (đọc điểm cực trị/giao điểm "
            "rồi lập luận về số nghiệm, khoảng đơn điệu của hàm hợp đơn giản, hoặc tìm m)."
        ),
        "medium": "Thông hiểu: đọc đồ thị rồi suy ra một kết luận (khoảng đồng biến, số nghiệm f(x) = k).",
    },
    "variation_table": {
        "very_hard": (
            "Vận dụng cao: từ bảng biến thiên xét hàm hợp g(x) = f(u(x)) hoặc số nghiệm của "
            "f(x) = m, |f(x)| = m, f(f(x)) = k; cần nhiều bước, đáp án duy nhất."
        ),
        "hard": "Vận dụng: kết hợp bảng biến thiên với tham số m hoặc với một hàm hợp đơn giản.",
        "medium": "Thông hiểu: đọc bảng biến thiên rồi suy ra cực trị, giá trị lớn nhất/nhỏ nhất trên đoạn.",
    },
    "sign_table": {
        "very_hard": "Vận dụng cao: dùng bảng xét dấu để giải bất phương trình chứa tham số hoặc hàm hợp.",
        "hard": "Vận dụng: từ bảng xét dấu giải bất phương trình tích/thương rồi kết hợp điều kiện.",
    },
    "solid_geometry": {
        "very_hard": (
            "Vận dụng cao: hình có thêm điểm phụ (tâm đáy O, trung điểm M, N...). Câu hỏi phải dựng "
            "thêm yếu tố (hình chiếu, giao tuyến, đường vuông góc chung) và nối ít nhất ba bước, ví "
            "dụ khoảng cách từ một điểm đến mặt phẳng, góc giữa hai mặt phẳng, khoảng cách giữa hai "
            "đường chéo nhau, hoặc thể tích một khối con; đáp án số duy nhất."
        ),
        "hard": (
            "Vận dụng: câu hỏi cần ít nhất hai bước (xác định hình chiếu/góc rồi tính bằng hệ thức "
            "lượng, hoặc tính thể tích qua chiều cao phải tìm)."
        ),
        "medium": "Thông hiểu: xác định một góc, một quan hệ song song/vuông góc hoặc thể tích trực tiếp.",
    },
    "coordinate_plane": {
        "very_hard": (
            "Vận dụng cao: tìm điểm hoặc tham số thỏa nhiều điều kiện (trực tâm, chân đường cao, điểm "
            "đối xứng, diện tích cho trước, tiếp tuyến của đường tròn, khoảng cách nhỏ nhất) qua ít "
            "nhất ba bước; đáp án duy nhất."
        ),
        "hard": "Vận dụng: kết hợp vectơ/phương trình đường thẳng để tìm một điểm hoặc tính diện tích, góc.",
        "medium": "Thông hiểu: tính tọa độ trung điểm, trọng tâm, độ dài, tích vô hướng hoặc viết phương trình.",
    },
    "linear_region": {
        "very_hard": (
            "Vận dụng cao: bài toán thực tế tối ưu (lợi nhuận, chi phí, khẩu phần) phải tự lập hệ bất "
            "phương trình, xác định đỉnh miền nghiệm và tìm giá trị lớn nhất/nhỏ nhất."
        ),
        "hard": "Vận dụng: tìm giá trị lớn nhất/nhỏ nhất của F(x; y) = ax + by trên miền nghiệm.",
    },
    "round_solid": {
        "very_hard": (
            "Vận dụng cao: vật thể ghép/khoét từ nhiều khối (trụ, nón, cầu, vành trụ) hoặc nung chảy "
            "một khối rồi đúc thành khối khác, trong tình huống thực tế; "
            "câu hỏi nối ít nhất ba bước (tính đường sinh hoặc bán kính, rồi diện tích/thể tích từng "
            "phần, rồi so sánh, tính phần còn lại, tỉ số hoặc chi phí, lượng vật liệu)."
        ),
        "hard": (
            "Vận dụng: vật thể ghép hoặc khoét từ hai khối; câu hỏi cần ít nhất hai bước (thể tích "
            "phần còn lại, tổng diện tích bề mặt cần sơn, tỉ số thể tích)."
        ),
        "medium": "Thông hiểu: một khối, tính đường sinh rồi diện tích xung quanh hoặc thể tích.",
        "always": ROUND_SOLID_STATEMENT_RULE,
    },
    "number_line": {
        "very_hard": "Vận dụng cao: tìm tham số m để giao/hợp các khoảng thỏa điều kiện (rỗng, khác rỗng, chứa nhau).",
        "hard": "Vận dụng: phép toán trên nhiều khoảng rồi biểu diễn kết quả hoặc đếm số nguyên.",
    },
    "venn_cardinality": {
        "very_hard": "Vận dụng cao: bài toán thực tế ba tập hợp, phải suy ra số phần tử của vùng chưa biết qua nhiều bước.",
        "hard": "Vận dụng: bài toán thực tế hai tập hợp cần suy ra số phần tử của phần bù hoặc phần chỉ thuộc một tập.",
    },
}
_FAMILY_LEVEL_RULES["general_triangle"] = {
    "very_hard": (
        "Vận dụng cao: bài toán thực tế (đo khoảng cách, chiều cao) phải dùng liên tiếp định lí "
        "sin, côsin và công thức diện tích; ít nhất ba bước."
    ),
    "hard": "Vận dụng: dùng định lí côsin rồi định lí sin hoặc công thức diện tích để tính.",
}


def family_level_rules(
    family: FigureFamily, blueprint: QuestionBlueprint, grade: int | None = None
) -> str:
    """Level rules for figures other than plane constructions.

    Args:
        family: Figure family of the slot.
        blueprint: The slot (its level).
        grade: School grade of the request.

    Returns:
        What the question must do at this level, and how much the figure must contain
        (the target the complexity gate checks), each line ending with a newline; ""
        for plane constructions (``_difficulty_rules`` covers them) or when nothing applies.
    """
    if family.guide:
        return ""
    rules = _FAMILY_LEVEL_RULES.get(family.name, {})
    rule = rules.get(blueprint.difficulty.value, "")
    if blueprint.difficulty.value == "hard" and rules.get("very_hard"):
        # A figure item at "Vận dụng" leans towards the exam's hardest figure items.
        rule = f"{rule} Ưu tiên nâng gần mức vận dụng cao: {rules['very_hard']}".strip()
    if rules.get("always"):
        rule = f"{rule}\n{rules['always']}".strip()
    figure = figure_level_rule(family.name, blueprint.difficulty, grade)
    return (f"{rule}\n" if rule else "") + figure


def _avoid_rule(avoid: Sequence[str]) -> str:
    """Tell the model which figures the assignment already has."""
    if not avoid:
        return ""
    listed = "\n".join(f"- {source}" for source in avoid[-4:])
    return (
        "Đề đã có các hình sau; hình mới phải khác cấu hình (khác dạng hình hoặc khác cách "
        f"dựng, không chỉ đổi số):\n{listed}\n"
    )


SCAFFOLD_RULES = (
    "Đây là bài hình học tổng hợp kiểu câu hình cuối đề thi, có hình minh họa kèm theo.\n"
    "- Đề bài (stem) mở đầu bằng TOÀN BỘ các câu dựng của figure_source, giữ đúng tên điểm và số "
    "liệu (học sinh đọc đủ dữ kiện bằng lời; hình chỉ để minh họa). Không viết 'như hình vẽ'.\n"
    "- Sau đó là ba ý khó dần, mỗi ý bắt đầu bằng 'a)', 'b)', 'c)':\n"
    "  a) chứng minh một tính chất nền tảng (tứ giác nội tiếp, tam giác cân/vuông, hai góc bằng nhau);\n"
    "  b) chứng minh một hệ thức hoặc hai tam giác đồng dạng, cần dùng kết quả ý a);\n"
    "  c) ý khó nhất: tính một đại lượng có đáp án số duy nhất (độ dài, số đo góc, diện tích) "
    "hoặc chứng minh một kết luận cần nối kết quả a) và b).\n"
    "- Không yêu cầu học sinh vẽ hình. Các ý phải đúng với đúng cấu hình trong figure_source.\n"
)


ILLUSTRATION_RULES = (
    "Hình vẽ chỉ minh họa (không ghi số đo), nên đề bài (stem) phải nêu bằng lời TOÀN BỘ số liệu "
    "của figure_source (giữ đúng các số), có thể nói 'như hình minh họa bên'. Đặt bài trong một "
    "tình huống thực tế khi phù hợp (bồn nước, cốc, quả bóng...). Câu hỏi có đáp án số duy nhất "
    "(diện tích xung quanh, diện tích toàn phần, thể tích, độ dài đường sinh, bán kính...); mức "
    "Vận dụng trở lên cần ít nhất hai bước (ví dụ tính đường sinh rồi diện tích, hoặc so sánh/ghép "
    "hai khối).\n"
)


def is_plane_construction(figure_source: str | None) -> bool:
    """The figure source is a plane-geometry construction (parsed sentence by sentence)."""
    return bool(parse_plane_construction_evidence(figure_source or "").statements)


def is_composite_problem(stem: str) -> bool:
    """The stem has the parts a), b), c) of an exam-style problem."""
    return all(re.search(rf"(?:^|[\s.:;]){part}\)", stem) for part in ("a", "b", "c"))


_FIGURE_NUMBER = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\d])")


def stem_states_figure(stem: str, figure_source: str) -> bool:
    """Every point and number of the construction is written in the stem."""
    plain = stem.replace("$", " ")
    figure_source = summary_of(figure_source)
    stem_points = set(
        re.findall(r"(?<![a-zà-ỹđA-Z])[A-Z](?:'|\d)?(?![a-zà-ỹđ])", plain)
    )
    stem_numbers = {n.replace(",", ".") for n in _FIGURE_NUMBER.findall(plain)}
    numbers = {n.replace(",", ".") for n in _FIGURE_NUMBER.findall(figure_source)}
    return figure_point_names(figure_source) <= stem_points and numbers <= stem_numbers


def _plane_question_rules(
    blueprint: QuestionBlueprint, grade: int | None = None
) -> str:
    return (
        f"{_difficulty_rules(blueprint, grade)}\n"
        "Đề bài bắt đầu kiểu 'Cho hình vẽ bên (độ dài tính theo cm)...' và có thể nêu quan hệ "
        "hình học bằng lời (tiếp tuyến, vuông góc, nội tiếp, trung điểm), nhưng không chép số đo "
        "nào có trong figure_source; học sinh đọc số đo trên hình."
    )


class FigureMcqDraft(McqDraft):
    """One-call MCQ draft with its figure source."""

    figure_source: str


class FigureMcqDraftWithSolution(McqDraftWithSolution):
    """One-call MCQ draft with an unverified answer and figure source."""

    figure_source: str


class FigureTrueFalseDraft(TrueFalseDraft):
    """One-call true/false draft with its figure source."""

    figure_source: str


class FigureTrueFalseDraftWithSolution(TrueFalseDraftWithSolution):
    """One-call true/false draft with unverified verdicts and figure source."""

    figure_source: str


class FigureEssayDraft(EssayDraft):
    """One-call essay stem with its figure source."""

    figure_source: str


# Families drawn by a generic renderer from a structured description (figure_ir).
FAMILY_IR_KIND: dict[str, str] = {
    "round_solid": "round",
    "solid_geometry": "solid",
    "coordinate_plane": "oxy",
    "coordinate_space": "oxyz",
    "function_graph": "graph",
}

FIGURE_IR_RULE = (
    "Ngoài figure_source, điền figure_ir: mô tả có cấu trúc của ĐÚNG hình đó (theo lược đồ JSON). "
    "Mọi số trong figure_ir phải có trong figure_source (không thêm số mới); tên điểm giữ nguyên; "
    "không bỏ sót chi tiết (mọi khối/điểm/đoạn/miền tô mà câu hỏi dùng). "
    "Nếu không mô tả được thì để figure_ir = null.\n"
)


def figure_ir_kind(family: FigureFamily) -> str | None:
    """The description kind a family's figures are drawn from, or None (wording templates)."""
    return None if family.guide else FAMILY_IR_KIND.get(family.name)


@lru_cache(maxsize=32)
def _with_figure_ir(base: type[BaseModel], kind: str) -> type[BaseModel]:
    body = FAMILY_MODELS[kind]  # type: ignore[index]
    return create_model(
        f"{base.__name__}With{kind.capitalize()}Figure",
        __base__=base,
        figure_ir=(
            body | None,
            Field(
                default=None,
                description="Mô tả có cấu trúc của hình trong figure_source.",
            ),
        ),
    )


def with_figure_ir_field(
    base: type[BaseModel], family: FigureFamily
) -> type[BaseModel]:
    """``base`` plus an optional ``figure_ir`` field of the family's description model."""
    kind = figure_ir_kind(family)
    return _with_figure_ir(base, kind) if kind else base


def attach_figure_ir(
    text: str, body: object, family: FigureFamily, stem: str = ""
) -> tuple[str, str]:
    """(figure_source, why the description was refused or "").

    A drawable description that invents no number becomes the figure source (readable
    summary + JSON); otherwise the plain text stays and the reason feeds the retry.
    """
    kind = figure_ir_kind(family)
    text = text.replace("$", "").strip()
    if kind is None or body is None:
        return text, ""
    try:
        ir = FigureIR.model_validate(
            {
                "kind": kind,
                kind: body.model_dump() if isinstance(body, BaseModel) else body,
            }
        )
    except ValueError as error:
        return text, f"figure_ir sai lược đồ: {str(error)[:200]}"
    found = problems(ir) + invented(ir, f"{text} {stem}")
    if found:
        return text, "figure_ir chưa dùng được: " + "; ".join(found[:4])
    return encode(ir), ""


async def generate_figure_question_draft(
    llm: StructuredLLM,
    blueprint: QuestionBlueprint,
    context: GenerationContext,
    family: FigureFamily,
    *,
    include_solution: bool,
    example: str,
    avoid: Sequence[str] = (),
    scope: str = "",
    grade: int | None = None,
) -> (
    FigureMcqDraft
    | FigureMcqDraftWithSolution
    | FigureTrueFalseDraft
    | FigureTrueFalseDraftWithSolution
    | FigureEssayDraft
):
    """Write figure data and its dependent question in one model response.

    The level rules (how much the figure contains, how many reasoning steps the question
    takes, what a hard item of this kind looks like) come from ``figures.levels`` for the
    slot's family and the request's grade.
    """
    response_model: (
        type[FigureMcqDraft]
        | type[FigureMcqDraftWithSolution]
        | type[FigureTrueFalseDraft]
        | type[FigureTrueFalseDraftWithSolution]
        | type[FigureEssayDraft]
    )
    if blueprint.question_type == QuestionKind.MCQ:
        response_model = (
            FigureMcqDraftWithSolution if include_solution else FigureMcqDraft
        )
        shape = "Write a stem and exactly four choices A-D."
        shape += (
            " Also return a short solution and one unverified model_answer label."
            if include_solution
            else " Do not return an answer or solution."
        )
    elif blueprint.question_type == QuestionKind.TRUE_FALSE:
        response_model = (
            FigureTrueFalseDraftWithSolution
            if include_solution
            else FigureTrueFalseDraft
        )
        shape = "Write a stem and four true/false statements."
        shape += (
            " Also return a short solution and unverified model_is_correct for each statement."
            if include_solution
            else " Do not return verdicts or a solution."
        )
    else:
        response_model = FigureEssayDraft
        shape = "Write only the essay problem stem; no answer or rubric."
    scaffold = blueprint.visual_role == VisualRole.SCAFFOLD
    illustration = scaffold and not family.guide
    if illustration:
        source_rule = (
            "First choose figure_source: one short Vietnamese sentence in exactly the "
            "example's shape and keywords, with changed numbers. "
        )
        extra = ILLUSTRATION_RULES + family_level_rules(family, blueprint, grade)
    elif family.guide:
        source_rule = (
            "First choose figure_source: a multi-step plane-geometry construction written "
            "only with the sentence patterns listed by the user, in the same style as the "
            "example but with a new configuration and new numbers. "
        )
        extra = f"{family.guide}\n" + (
            f"{_difficulty_rules(blueprint, grade)}\n{SCAFFOLD_RULES}"
            if scaffold
            else f"{_plane_question_rules(blueprint, grade)}\n"
        )
    elif figure_ir_kind(family):
        source_rule = (
            "First choose figure_source: short Vietnamese sentences in the example's style, "
            "with your own configuration and numbers, adding the auxiliary elements the "
            "level asks for. "
        )
        extra = family_level_rules(family, blueprint, grade)
    else:
        source_rule = (
            "First choose figure_source: one or two short Vietnamese sentences, "
            "using exactly the example's shape and keywords, with changed numbers. "
        )
        extra = family_level_rules(family, blueprint, grade)
    extra += question_level_rule(blueprint.question_type, blueprint.difficulty, grade)
    draft_model = response_model
    if figure_ir_kind(family):
        extra += FIGURE_IR_RULE + example_ir_text(example)
        response_model = with_figure_ir_field(response_model, family)  # type: ignore[assignment]
    student_rule = (
        "The stem states every number of figure_source in words and refers to the figure "
        "only as an illustration. "
        if illustration
        else (
            "The stem restates the whole construction in words, then asks parts a), b), c). "
            if scaffold
            else "The student stem must refer to the figure and must not repeat its "
            "formulas, coordinates, or numeric data. "
            f"{shape} Do not reveal the figure data in student-facing text."
        )
    )
    parsed = await llm.create_structured_completion(
        messages=[
            {
                "role": "system",
                "content": (
                    "Create one Vietnamese school math question with a figure. "
                    f"{source_rule}"
                    "Use plain text without LaTeX for figure_source. "
                    "Then write the question from that exact figure_source. "
                    f"{student_rule}" + (shape if scaffold else "")
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Chủ đề: {blueprint.topic}\n"
                    f"Loại hình: {family.name}\n"
                    f"Mức độ: {blueprint.difficulty.level_label()}\n"
                    f"Mẫu dữ kiện hình: {example}\n"
                    f"{extra}"
                    f"{scope}"
                    f"{_avoid_rule(avoid)}"
                    "Kiến thức tham khảo (không chép đề mẫu):\n"
                    f"{context.prompt_text or 'Không có mục tri thức phù hợp.'}\n"
                ),
            },
        ],
        response_model=response_model,
        temperature=0.7,
    )
    if not isinstance(parsed, draft_model):
        raise TypeError("Figure question generator returned an unexpected payload")
    return parsed


_DATA_FRAGMENTS = (
    r"(?:y|f\s*\(\s*x\s*\))\s*=\s*[\dxyzt\s+\-*/^().√]+",
    r"\b[A-Z]\s*\(\s*-?\d[^)]*\)",
    r"\b[A-Z]{2}\s*=\s*\d+(?:[.,]\d+)?",
    r"(?:góc|\\widehat\{?|∠)\s*[A-Z]{1,3}\}?\s*=\s*\d+(?:[.,]\d+)?",
    r"\(\s*[A-Z]\s*;\s*\d+(?:[.,]\d+)?",
    r"\bR\s*=\s*\d+(?:[.,]\d+)?",
    r"[\dxyzt][\dxyzt\s+\-*/^.]*[≤≥<>]=?\s*-?[\dxyzt.]+",
    r"[\[(]\s*-?\d[^\])]*[\])]",
)


def _compact(text: str) -> str:
    return re.sub(r"[\s$\\{}]", "", text).casefold()


def figure_data_fragments(figure_source: str) -> list[str]:
    """Formulas, coordinates, lengths, and intervals that only the figure may show."""
    fragments: list[str] = []
    figure_source = summary_of(figure_source)
    for pattern in _DATA_FRAGMENTS:
        for match in re.finditer(pattern, figure_source):
            compact = _compact(match.group(0)).rstrip(".,")
            if (
                len(compact) >= 3
                and re.search(r"\d", compact)
                and compact not in fragments
            ):
                fragments.append(compact)
    return fragments


def stem_leaks_figure_data(stem: str, figure_source: str) -> bool:
    """True when the stem restates data the student should read from the figure."""
    compact_stem = _compact(stem)
    return any(
        fragment in compact_stem for fragment in figure_data_fragments(figure_source)
    )


def stem_is_figure_dependent(stem: str, figure_source: str) -> bool:
    """The stem must point at the figure and must not copy its data."""
    return references_provided_visual(stem) and not stem_leaks_figure_data(
        stem, figure_source
    )


def _student_texts(
    question: GeneratedMcq | GeneratedTrueFalse | GeneratedEssay,
) -> list[str]:
    texts = [question.stem]
    if isinstance(question, GeneratedMcq):
        texts.extend(choice.content for choice in question.choices)
        texts.append(question.solution)
    elif isinstance(question, GeneratedTrueFalse):
        texts.extend(statement.content for statement in question.statements)
        texts.append(question.solution)
    else:
        texts.append(question.final_answer)
    return [text for text in texts if text]


def question_leaks_figure_data(
    question: GeneratedMcq | GeneratedTrueFalse | GeneratedEssay,
    figure_source: str,
) -> bool:
    """True when any text a student may read restates the figure data."""
    return any(
        stem_leaks_figure_data(text, figure_source) for text in _student_texts(question)
    )


def accepts_figure_question(
    question: GeneratedMcq | GeneratedTrueFalse | GeneratedEssay,
    figure_source: str,
) -> bool:
    """Keep a figure question only when it is verified and uses the figure as its role says.

    A data figure must be the only place the student can read the data; a scaffold
    problem states the whole construction and has the parts a), b), c).
    """
    from app.services.stem_visual.templates.round_schematic import figure_stem_mismatch

    if figure_stem_mismatch(split_figure_data(question.stem), figure_source):
        # The figure shows other solids, or puts them the other way up.
        return False
    if question.visual_role == VisualRole.SCAFFOLD:
        stem = split_figure_data(question.stem)
        return (
            question.verification_status == VerificationStatus.PASSED
            # A composite geometry problem has parts a), b), c); an illustrated solid need not.
            and (is_composite_problem(stem) or not is_plane_construction(figure_source))
            and stem_states_figure(stem, figure_source)
        )
    return (
        question.verification_status == VerificationStatus.PASSED
        and references_provided_visual(question.stem)
        and not question_leaks_figure_data(question, figure_source)
    )


def strip_figure_data(text: str, figure_source: str) -> str:
    """Remove copied figure formulas from student-facing text."""
    cleaned = split_figure_data(text or "")
    fragments = set(figure_data_fragments(figure_source))
    if not cleaned or not fragments:
        return cleaned

    def _drop(match: re.Match[str]) -> str:
        compact = _compact(match.group(0)).rstrip(".,")
        if compact in fragments or any(fragment in compact for fragment in fragments):
            return ""
        return match.group(0)

    for pattern in _DATA_FRAGMENTS:
        cleaned = re.sub(pattern, _drop, cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip(" ,;:\n")


def salvage_figure_question(
    question: GeneratedMcq | GeneratedTrueFalse | GeneratedEssay,
    figure_source: str,
) -> GeneratedMcq | GeneratedTrueFalse | GeneratedEssay:
    """Keep a passed item when the reviewer only leaked the formula into the solution."""
    updates: dict[str, object] = {"stem": split_figure_data(question.stem)}
    if question.visual_role == VisualRole.SCAFFOLD:
        return question.model_copy(
            update=updates
        )  # the stem states the data on purpose
    if isinstance(question, GeneratedMcq):
        updates["solution"] = strip_figure_data(question.solution, figure_source)
        if not updates["solution"]:
            updates["solution"] = (
                "Từ hình vẽ, chọn phương án đúng với đặc điểm của đồ thị."
            )
    elif isinstance(question, GeneratedTrueFalse):
        updates["solution"] = strip_figure_data(question.solution, figure_source)
    else:
        updates["final_answer"] = strip_figure_data(
            question.final_answer, figure_source
        )
    return question.model_copy(update=updates)


_VISUAL = r"(?:hình(?:\s+vẽ)?|đồ\s+thị|bảng(?:\s+(?:biến\s+thiên|xét\s+dấu))?|sơ\s+đồ)"
_WHERE = (
    r"(?:\s+(?:bên(?:\s+(?:dưới|cạnh))?|dưới(?:\s+đây)?|sau(?:\s+đây)?|trên|đã\s+cho))?"
)
# Phrases that point the student at a figure; removed when the figure could not be drawn.
_FIGURE_REFERENCES = (
    # "Cho hình vẽ bên (độ dài tính theo cm)." / "Cho đồ thị như hình bên, ..." as a lead-in.
    rf"(?:^|(?<=[.!?:]\s))cho\s+{_VISUAL}{_WHERE}\s*(?:\([^)]*\))?\s*(?:[.,:;]\s*(?:(?:trong\s+đó|với)\b)?|\s+(?:trong\s+đó|với)\b)\s*",
    # "Dựa vào hình vẽ (bên), ..." / "Quan sát đồ thị, ..."
    rf"\b(?:dựa\s+(?:vào|trên)|căn\s+cứ\s+vào|quan\s+sát|nhìn\s+vào|từ|theo)\s+{_VISUAL}{_WHERE}\s*(?:\([^)]*\))?\s*,?\s*",
    # "... như hình vẽ (bên)" / "(xem hình)" / "ở hình bên" / "trên hình"
    rf"\s*\((?:xem|như|theo)\s+{_VISUAL}{_WHERE}\)",
    rf",?\s*(?:như|ở|trong|trên)\s+{_VISUAL}{_WHERE}\b(?!\s+(?:tam|tứ|vuông|chữ|thang|thoi|bình|tròn|học|chóp|hộp))",
)


def remove_figure_references(stem: str) -> str:
    """Drop phrases that send the student to a figure that does not exist."""
    cleaned = stem
    for pattern in _FIGURE_REFERENCES:
        cleaned = re.sub(pattern, " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,;:?])", r"\1", cleaned)
    cleaned = re.sub(
        r"([.!?:]\s*)([a-zà-ỹđ])", lambda m: m.group(1) + m.group(2).upper(), cleaned
    )
    cleaned = cleaned.strip(" ,;")
    return cleaned[:1].upper() + cleaned[1:] if cleaned else cleaned


def demote_figure_question_to_text(
    question: GeneratedMcq | GeneratedTrueFalse | GeneratedEssay,
    figure_source: str,
) -> GeneratedMcq | GeneratedTrueFalse | GeneratedEssay:
    """Keep the last draft as a text item instead of regenerating the slot.

    The figure data moves into the stem and every pointer to the missing figure is
    removed, so the item is complete without a drawing.
    """
    stem = remove_figure_references(split_figure_data(question.stem))
    source = summary_of(figure_source)
    states_figure = question.visual_role == VisualRole.SCAFFOLD and stem_states_figure(
        stem, source
    )
    if source and not states_figure and _compact(source) not in _compact(stem):
        source = source if source.endswith((".", "!", "?")) else f"{source}."
        stem = f"{source} {stem}".strip()
    return question.model_copy(
        update={
            "stem": stem,
            "visual_role": VisualRole.NONE,
            "figure_source": None,
            "reject_reasons": list(question.reject_reasons),
        }
    )


def figure_measurements(figure_source: str) -> str:
    """Exact measurements of a plane construction, or "" for other figures."""
    if parse_plane_construction_evidence(figure_source).statements:
        return construction_measurements(figure_source)
    return ""


def with_figure_data(stem: str, figure_source: str) -> str:
    """Stem plus hidden figure data, used only for answer checking."""
    hidden = summary_of(figure_source)
    measurements = figure_measurements(hidden)
    if measurements:
        hidden += f" Số đo chính xác trên hình dựng: {measurements}"
    return f"{split_figure_data(stem)}{FIGURE_DATA_MARKER}{hidden}"


def figure_parse_feedback(figure_source: str) -> str:
    """Why a plane construction could not be drawn, for the retry prompt."""
    evidence = parse_plane_construction_evidence(figure_source)
    return evidence.reason or ""


def split_figure_data(stem: str) -> str:
    """Drop the hidden figure data appended for answer checking."""
    return stem.split(FIGURE_DATA_MARKER, 1)[0].rstrip()


async def figure_domain(figure_source: str, question_type: QuestionKind) -> str | None:
    """Return the ProblemData domain when a template can draw this figure."""
    snapshot = FinalQuestionSnapshot(
        job_id="figure-check",
        sequence=1,
        question_type=question_type,
        stem=figure_source,
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="figure-check",
    )
    extracted = await RuleBasedProblemExtractor().extract_problem_data(snapshot)
    if not extracted.is_successful or extracted.candidate_data is None:
        return None
    if (
        not DefaultProblemValidator()
        .validate_problem(snapshot, extracted.candidate_data)
        .is_valid
    ):
        return None
    return extracted.candidate_data.domain


async def generate_figure_source(
    llm: StructuredLLM,
    blueprint: QuestionBlueprint,
    context: GenerationContext,
    family: FigureFamily,
    *,
    example: str | None = None,
    previous_failed: str | None = None,
    avoid: Sequence[str] = (),
    feedback: str | None = None,
    scope: str = "",
    grade: int | None = None,
) -> tuple[str, str]:
    """Ask the model for the figure data that the stem will refer to.

    Returns the figure source and, when its structured description was refused, why.

    ``feedback`` explains why ``previous_failed`` was refused (not drawable, or too
    simple for the level); without it the parser's reason is used.
    """
    sample = example or family.example
    # Drawn from a description: the wording need not match a template.
    described = figure_ir_kind(family) is not None and not family.guide
    retry_hint = ""
    if previous_failed:
        too_simple = bool(feedback) and not (feedback or "").startswith("figure_ir")
        if feedback is None:
            feedback = figure_parse_feedback(previous_failed) if family.guide else ""
        if too_simple:
            fix = f"Lỗi: {feedback} Giữ dạng hình, thêm các yếu tố còn thiếu. "
        elif feedback:
            fix = f"Lỗi: {feedback} Viết lại, mỗi câu đúng một mẫu cho phép. "
        else:
            fix = "Chép đúng dạng câu mẫu, chỉ đổi số. "
        retry_hint = (
            (
                "Lần trước hình vẽ được nhưng chưa đạt. "
                if too_simple
                else "Lần trước không đúng khuôn mẫu vẽ. "
            )
            + (
                fix
                if not (described and not feedback)
                else "Mô tả lại hình trong figure_ir. "
            )
            + f"Bản trước: {summary_of(previous_failed)}\n"
        )
    user = (
        f"Chủ đề: {blueprint.topic}\n"
        f"Mức độ: {blueprint.difficulty.level_label()}\n"
        + (
            f"Mẫu dữ kiện hình (cùng dạng hình, tự chọn cấu hình và số liệu): {sample}\n"
            if described
            else f"Mẫu dữ kiện hình (giữ đúng dạng, đổi số): {sample}\n"
        )
        + (
            f"{_difficulty_rules(blueprint, grade)}\n"
            if family.guide
            else family_level_rules(family, blueprint, grade)
        )
        + question_level_rule(blueprint.question_type, blueprint.difficulty, grade)
        + (FIGURE_IR_RULE + example_ir_text(sample) if figure_ir_kind(family) else "")
        + scope
        + f"{retry_hint}"
        + _avoid_rule(avoid)
        + "Kiến thức tham khảo (không chép đề mẫu):\n"
        f"{context.prompt_text or 'Không có mục tri thức phù hợp.'}\n"
    )
    system = (
        _CONSTRUCTION_SYSTEM.format(guide=family.guide)
        if family.guide
        else _DESCRIBED_FIGURE_SYSTEM if described else _FIGURE_SYSTEM
    )
    parsed = await llm.create_structured_completion(
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        response_model=with_figure_ir_field(FigureSourceDraft, family),
        temperature=0.7,
    )
    if not isinstance(parsed, FigureSourceDraft):
        raise TypeError("Figure source generator returned an unexpected payload")
    return attach_figure_ir(
        parsed.figure_source, getattr(parsed, "figure_ir", None), family
    )
