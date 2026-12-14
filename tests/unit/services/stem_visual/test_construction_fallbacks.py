"""Figures outside the fixed templates: phrasing variants, LLM rewrite guard, failures."""

import pytest
from app.core.exceptions import RetryableJobError
from app.schemas.stem_visual import Necessity, VisualPolicy, VisualStatus
from app.services.stem_visual import construction_rewriter as rewriter_module
from app.services.stem_visual.construction_rewriter import (
    ConstructionRewrite,
    LlmConstructionRewriter,
    accept_rewrite,
)
from app.services.stem_visual.need_assessor import DefaultNeedAssessor
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from app.services.stem_visual.templates import plane_construction
from app.services.stem_visual.templates.general_triangle import TemplateMatchStatus
from app.services.stem_visual.templates.plane_construction import (
    parse_plane_construction_evidence,
    run_construction,
)

from tests.unit.services.stem_visual.test_plane_construction_template import (
    HARD_FIGURES,
)
from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)

# ---------------------------------------------------------------------------
# Common textbook phrasings the grammar now reads directly
# ---------------------------------------------------------------------------

PHRASINGS = {
    "Từ điểm M ở ngoài (O; R) vẽ hai tiếp tuyến MA, MB tới đường tròn. Chứng minh MO vuông góc AB.": {
        "O",
        "M",
        "A",
        "B",
    },
    "Cho hình thang cân ABCD (AB // CD) có AB = 4 cm, CD = 10 cm, AD = 5 cm. Kẻ đường cao AH.": {
        "A",
        "B",
        "C",
        "D",
        "H",
    },
    "Cho tam giác ABC vuông tại A, đường cao AH. Biết AB = 6 cm, AC = 8 cm.": {
        "A",
        "B",
        "C",
        "H",
    },
    "Cho tam giác ABC vuông tại A có đường cao AH, AB = 6 cm, AC = 8 cm.": {
        "A",
        "B",
        "C",
        "H",
    },
    "Cho (O; 5 cm), dây AB = 8 cm. Kẻ OH vuông góc với AB tại H.": {"O", "A", "B", "H"},
    "Cho tam giác ABC có AB = 5 cm, AC = 12 cm, BC = 13 cm. Kẻ phân giác AD.": {
        "A",
        "B",
        "C",
        "D",
    },
    "Cho tam giác nhọn ABC có AB=13, AC=15, BC=14. Kẻ đường cao AH xuống BC, trung tuyến AM và đường tròn ngoại tiếp.": {
        "A",
        "B",
        "C",
        "H",
        "M",
    },
}


@pytest.mark.parametrize("stem", list(PHRASINGS))
def test_textbook_phrasings_are_constructed(stem: str):
    state, statements = run_construction(stem)
    assert set(state.points) >= PHRASINGS[stem]
    assert len(statements) >= 2


def test_isosceles_trapezoid_uses_the_given_leg():
    state, _ = run_construction(
        "Cho hình thang cân ABCD có hai đáy AB = 4 cm, CD = 10 cm, cạnh bên 5 cm."
    )
    (ax, ay), (dx, dy) = state.points["A"], state.points["D"]
    assert ((ax - dx) ** 2 + (ay - dy) ** 2) ** 0.5 == pytest.approx(5.0)
    assert not state.free


def test_altitude_to_side_lands_on_that_side():
    state, _ = run_construction(
        "Cho tam giác ABC có AB = 13, AC = 15, BC = 14. Kẻ đường cao AH xuống BC."
    )
    assert state.points["H"] == pytest.approx((5.0, 0.0))


def test_step_that_drops_a_given_number_is_rejected():
    # The grammar reads "dây AB" but would silently ignore "= 8 cm" in this odd wording.
    evidence = parse_plane_construction_evidence(
        "Cho đường tròn (O; 5 cm). Kẻ dây AB dài khoảng 8 cm theo hướng bất kỳ."
    )
    assert evidence.match_status != TemplateMatchStatus.SUPPORTED


def test_solver_crash_becomes_unsupported_not_an_exception(monkeypatch):
    def boom(_text):
        raise ZeroDivisionError("bug")

    monkeypatch.setattr(plane_construction, "run_construction", boom)
    evidence = parse_plane_construction_evidence(HARD_FIGURES["tangent_secant"])
    assert evidence.match_status == TemplateMatchStatus.UNSUPPORTED
    assert evidence.detail_code == "UNSUPPORTED_VISUAL_SCOPE"


# ---------------------------------------------------------------------------
# AUTO policy during assignment generation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("key", list(HARD_FIGURES))
def test_auto_offers_optional_figure_for_multi_step_construction(key: str):
    result = DefaultNeedAssessor().assess_need(
        make_snapshot(HARD_FIGURES[key]), policy=VisualPolicy.AUTO
    )
    assert result.status == VisualStatus.PENDING
    assert result.necessity == Necessity.OPTIONAL
    assert result.is_required is False


@pytest.mark.parametrize(
    "stem",
    [
        "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC.",
        "Giải phương trình x^2 - 5x + 6 = 0.",
        "Cho đường tròn (O; 5 cm). Tính chu vi đường tròn.",
    ],
)
def test_auto_keeps_simple_questions_text_only(stem: str):
    result = DefaultNeedAssessor().assess_need(
        make_snapshot(stem), policy=VisualPolicy.AUTO
    )
    assert result.status in (VisualStatus.NOT_REQUIRED, VisualStatus.UNSUPPORTED)


# ---------------------------------------------------------------------------
# LLM rewrite guard
# ---------------------------------------------------------------------------

ODD_STEM = (
    "Đường tròn tâm O có bán kính 5 cm; điểm A cách tâm O một khoảng 13 cm. "
    "Hai đường thẳng đi qua A tiếp xúc với đường tròn tại B và C. Chứng minh OA vuông góc BC."
)
GOOD_REWRITE = [
    "Cho đường tròn (O; 5 cm)",
    "Điểm A nằm ngoài đường tròn (O) sao cho OA = 13 cm",
    "Kẻ các tiếp tuyến AB, AC với (O) (B, C là các tiếp điểm)",
]


def test_odd_wording_is_not_parsed_by_rules_alone():
    assert (
        parse_plane_construction_evidence(ODD_STEM).match_status
        != TemplateMatchStatus.SUPPORTED
    )


def test_guard_accepts_faithful_rewrite():
    assert accept_rewrite(ODD_STEM, GOOD_REWRITE) is not None


def test_guard_rejects_invented_point():
    assert (
        accept_rewrite(ODD_STEM, [*GOOD_REWRITE, "Gọi H là giao điểm của OA và BC"])
        is None
    )


def test_guard_rejects_invented_number():
    bad = [
        "Cho đường tròn (O; 5 cm)",
        "Điểm A nằm ngoài đường tròn (O) sao cho OA = 12 cm",
        GOOD_REWRITE[2],
    ]
    assert accept_rewrite(ODD_STEM, bad) is None


def test_guard_rejects_dropped_data():
    dropped = [
        "Cho đường tròn (O; 5 cm)",
        "Điểm A nằm ngoài đường tròn (O)",
        GOOD_REWRITE[2],
    ]
    assert accept_rewrite(ODD_STEM, dropped) is None


def test_guard_rejects_rewrite_the_solver_cannot_draw():
    assert (
        accept_rewrite(
            ODD_STEM,
            ["Cho đường tròn (O; 5 cm)", "A và O cách nhau 13 cm, B C tiếp xúc"],
        )
        is None
    )


class FakeLlm:
    def __init__(self, reply=None, error: Exception | None = None):
        self.reply, self.error, self.calls = reply, error, 0

    async def create_structured_completion(
        self, messages, response_model, model=None, temperature=0.0
    ):
        self.calls += 1
        if self.error:
            raise self.error
        return self.reply


@pytest.mark.asyncio
async def test_pipeline_draws_odd_wording_through_guarded_rewrite():
    llm = FakeLlm(ConstructionRewrite(drawable=True, statements=GOOD_REWRITE))
    snapshot = make_snapshot(ODD_STEM)
    hash_before = compute_canonical_snapshot_hash(snapshot)
    result = await StemVisualPipeline(
        construction_rewriter=LlmConstructionRewriter(llm)
    ).run_pipeline(snapshot, policy=VisualPolicy.REQUIRED)
    assert llm.calls == 1
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data.domain == "math.plane_construction"
    # The question itself and its identity are untouched.
    assert snapshot.construction_text is None
    assert compute_canonical_snapshot_hash(snapshot) == hash_before
    assert "constructionText" not in snapshot.model_dump_json(by_alias=True)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "llm",
    [
        # The real client maps provider errors to typed AIServiceError subclasses.
        FakeLlm(error=RetryableJobError("llm down")),
        FakeLlm(ConstructionRewrite(drawable=False)),
        FakeLlm(
            ConstructionRewrite(drawable=True, statements=["Cho đường tròn (O; 5 cm)"])
        ),
        FakeLlm(
            ConstructionRewrite(
                drawable=True, statements=[*GOOD_REWRITE, "Gọi K là trung điểm của BC"]
            )
        ),
    ],
)
async def test_failed_or_rejected_rewrite_keeps_old_behaviour(llm):
    result = await StemVisualPipeline(
        construction_rewriter=LlmConstructionRewriter(llm)
    ).run_pipeline(make_snapshot(ODD_STEM), policy=VisualPolicy.REQUIRED)
    baseline = await StemVisualPipeline().run_pipeline(
        make_snapshot(ODD_STEM), policy=VisualPolicy.REQUIRED
    )
    assert result.status == baseline.status
    assert result.status != VisualStatus.SPEC_GENERATED


@pytest.mark.asyncio
async def test_no_llm_call_when_rules_already_draw_or_text_is_not_plane_geometry():
    llm = FakeLlm(ConstructionRewrite(drawable=True, statements=GOOD_REWRITE))
    rewriter = LlmConstructionRewriter(llm)
    for stem in (
        HARD_FIGURES["tangent_secant"],
        "Giải phương trình x^2 - 5x + 6 = 0.",
        "Cho hình chóp S.ABCD có đáy là hình vuông.",
    ):
        assert (
            await rewriter.rewrite(make_snapshot(stem), VisualPolicy.REQUIRED) is None
        )
    assert await rewriter.rewrite(make_snapshot(ODD_STEM), VisualPolicy.OFF) is None
    assert llm.calls == 0


def test_rewriter_module_has_no_answer_access():
    # The prompt only ever receives the figure text, never the solution.
    assert "solution" not in rewriter_module._SYSTEM_PROMPT.lower()


def test_free_point_on_a_diameter_circle_avoids_degenerate_spot():
    text = (
        "Cho đường tròn (I) đường kính PQ = 6 cm. Lấy điểm K thuộc đường tròn (I). "
        "Kẻ KE vuông góc với PQ tại E. Tiếp tuyến tại K cắt đường thẳng PQ tại T."
    )
    state, statements = run_construction(text)
    assert len(statements) == 4
    assert state.points["E"] != pytest.approx(state.points["I"])


def test_guard_accepts_semantic_restatement_from_prompt_example():
    source = (
        "Đường tròn tâm I đường kính PQ dài 6 cm. K là một điểm trên đường tròn; đoạn vuông góc hạ từ K "
        "xuống PQ có chân E. Đường thẳng tiếp xúc với đường tròn tại K gặp đường thẳng PQ ở T."
    )
    statements = [
        "Cho đường tròn (I) đường kính PQ = 6 cm",
        "Lấy điểm K thuộc đường tròn (I)",
        "Kẻ KE vuông góc với PQ tại E",
        "Tiếp tuyến tại K cắt đường thẳng PQ tại T",
    ]
    assert accept_rewrite(source, statements) is not None


@pytest.mark.asyncio
async def test_measured_trapezoid_is_drawn_to_scale_not_as_generic_schematic():
    stem = "Cho hình thang cân ABCD có hai đáy AB = 4 cm, CD = 10 cm, cạnh bên 5 cm. Tính đường cao."
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(stem), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data.domain == "math.plane_construction"


@pytest.mark.asyncio
async def test_guard_not_flag_decides_when_model_says_not_drawable():
    llm = FakeLlm(ConstructionRewrite(drawable=False, statements=GOOD_REWRITE))
    assert (
        await LlmConstructionRewriter(llm).rewrite(
            make_snapshot(ODD_STEM), VisualPolicy.REQUIRED
        )
        is not None
    )


def test_perpendicular_dropped_from_a_point_is_not_an_angle_of_depression():
    from app.services.stem_visual.templates.schematic import parse_schematic_evidence

    evidence = parse_schematic_evidence("Đoạn vuông góc hạ từ N xuống PQ có chân F.")
    assert evidence.kind != "shadow"
