"""Structured figure descriptions (figure_ir): schema, checks, renderers and wiring, per chapter."""

from __future__ import annotations

import pytest
from app.schemas.assignment_generation import (
    FigureSourceDraft,
    QuestionBlueprint,
    QuestionKind,
)
from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    PointElement,
    PolylineElement,
    SegmentElement,
    VisualPolicy,
)
from app.services.assignment_generation.figure_first import (
    attach_figure_ir,
    figure_domain,
    figure_ir_kind,
    stem_states_figure,
    with_figure_data,
    with_figure_ir_field,
)
from app.services.assignment_generation.figures.catalog import FIGURE_FAMILIES
from app.services.assignment_generation.visual_affinity import (
    _slot_family,
    classify_topic,
)
from app.services.figure_ir.check import invented, problems
from app.services.figure_ir.codec import MARKER, decode, encode, summary_of
from app.services.figure_ir.detect import guess_kind
from app.services.figure_ir.graph_math import compile_expression
from app.services.figure_ir.models import FigureIR
from app.services.figure_ir.render import render_ir
from app.services.stem_visual.figure_ir_extractor import (
    ChainedRewriter,
    LlmFigureDescriber,
    draft_model,
)
from app.services.stem_visual.native_svg_renderer import NativeSvgRenderer
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from app.services.stem_visual.taxonomy import VisualFamily, classify_visual
from app.services.stem_visual.templates.figure_ir import parse_figure_ir_evidence
from app.services.stem_visual.templates.round_schematic import figure_stem_mismatch


def _ir(data: dict) -> FigureIR:
    return FigureIR.model_validate(data)


def _dashed(canvas, prefix: str) -> set[str]:  # type: ignore[no-untyped-def]
    return {
        e.id.split("_", 2)[2]
        for e in canvas.elements
        if isinstance(e, PolylineElement)
        and e.style == "dashed"
        and e.id.startswith(prefix)
    }


def _solid(canvas, prefix: str) -> set[str]:  # type: ignore[no-untyped-def]
    return {
        e.id.split("_", 2)[2]
        for e in canvas.elements
        if isinstance(e, PolylineElement)
        and e.style == "solid"
        and e.id.startswith(prefix)
    }


def _texts(canvas) -> list[str]:  # type: ignore[no-untyped-def]
    return [e.text for e in canvas.elements if hasattr(e, "text")]


async def _pipeline(ir: FigureIR, stem: str = "Cho hình vẽ bên. Tính giá trị cần tìm."):
    snapshot = FinalQuestionSnapshot(
        job_id="j",
        sequence=1,
        question_type="essay",
        stem=stem,
        final_answer="1",
        verification_status="passed",
        snapshot_hash="pending",
        figure_source=encode(ir),
        visual_role="data",
    )
    snapshot = snapshot.model_copy(
        update={"snapshot_hash": compute_canonical_snapshot_hash(snapshot)}
    )
    return await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )


# --- Grade 9, chapter X: cylinder, cone, sphere --------------------------------------------

FUNNEL_RING_BAND = {
    "kind": "round",
    "round": {
        "bodies": [
            {
                "segments": [
                    {"kind": "ring", "r": 4, "r2": 3, "h": 2},
                    {"kind": "cylinder", "r": 3, "h": 5},
                    {"kind": "cone", "r": 3, "h": 4, "apex": "down"},
                ],
                "collars": [{"kind": "band", "on": 1, "from_top": 1, "h": 2}],
            }
        ]
    },
}
RECAST = {
    "kind": "round",
    "round": {
        "arrangement": "side_by_side",
        "arrow": True,
        "bodies": [
            {"segments": [{"kind": "sphere", "r": 5}]},
            {"segments": [{"kind": "cylinder", "r": 3, "h": 10}]},
        ],
    },
}


def test_round_stack_is_drawn_with_every_given_length() -> None:
    canvas = render_ir(_ir(FUNNEL_RING_BAND))
    texts = _texts(canvas)
    for value in ("4 cm", "3 cm", "2 cm", "5 cm", "1 cm"):
        assert value in texts
    assert {"O", "A", "S"} <= set(canvas.points)
    # The apex of the funnel is below the mouth.
    assert canvas.points["S"][1] > canvas.points["O"][1]
    # The back half of each joint circle is hidden.
    assert any(
        e.style == "dashed"
        for e in canvas.elements
        if isinstance(e, PolylineElement) and "joint" in e.id
    )


def test_cone_above_puts_the_apex_on_top() -> None:
    canvas = render_ir(
        _ir(
            {
                "kind": "round",
                "round": {
                    "bodies": [
                        {
                            "segments": [
                                {"kind": "cone", "r": 3, "l": 5},
                                {"kind": "cylinder", "r": 3, "h": 8},
                            ]
                        }
                    ]
                },
            }
        )
    )
    assert canvas.points["S"][1] < min(
        y for name, (_, y) in canvas.points.items() if name != "S"
    )
    assert "5 cm" in _texts(canvas)


def test_recast_draws_two_solids_with_an_arrow() -> None:
    canvas = render_ir(_ir(RECAST))
    assert canvas.points["O"][0] < 400 < canvas.points["I"][0]
    assert any(e.id.startswith("curve_arrow") for e in canvas.elements)


def test_round_mismatch_reads_the_description() -> None:
    source = encode(_ir(FUNNEL_RING_BAND))
    stem = "Một cái phễu có vành ở miệng, phần trên là hình trụ quấn một dải băng, phần dưới là hình nón."
    assert figure_stem_mismatch(stem, source) == ""
    assert "sai phía" in figure_stem_mismatch(
        "Một tháp có vành, quấn dải băng, hình nón đặt phía trên hình trụ.", source
    )
    assert "thiếu" in figure_stem_mismatch(
        "Một vật gồm hình trụ, hình nón, vành, dải và nửa hình cầu.", source
    )


def test_round_checks_name_what_is_wrong() -> None:
    bad = _ir(
        {
            "kind": "round",
            "round": {
                "bodies": [
                    {
                        "segments": [
                            {"kind": "sphere", "r": 2},
                            {"kind": "cylinder", "r": 2, "h": 3},
                        ]
                    }
                ]
            },
        }
    )
    assert problems(bad)


# --- Grade 11, chapters IV and VII: parallel and perpendicular relations in space ----------

PYRAMID = {
    "kind": "solid",
    "solid": {
        "kind": "pyramid",
        "base": "square",
        "base_vertices": ["A", "B", "C", "D"],
        "apex": "S",
        "apex_over": "vertex",
        "apex_ref": "A",
        "lengths": [{"edge": "AB", "value": 2}, {"edge": "SA", "value": 3}],
        "points": [
            {"name": "O", "kind": "center"},
            {"name": "M", "kind": "midpoint", "of": ["S", "C"]},
        ],
        "segments": ["SO", "OM"],
    },
}
BOX = {
    "kind": "solid",
    "solid": {
        "kind": "box",
        "base": "rectangle",
        "base_vertices": ["A", "B", "C", "D"],
        "top_vertices": ["A'", "B'", "C'", "D'"],
        "lengths": [
            {"edge": "AB", "value": 4},
            {"edge": "AD", "value": 3},
            {"edge": "AA'", "value": 5},
        ],
        "sections": [["A", "C", "B'"]],
        "vectors": ["AB", "AC'"],
    },
}


def test_hidden_edges_of_a_pyramid_are_dashed() -> None:
    canvas = render_ir(_ir(PYRAMID))
    assert _dashed(canvas, "curve_edge") == {"AD", "CD", "DS"}
    assert {"AB", "BC", "AS", "BS", "CS"} <= _solid(canvas, "curve_edge")
    # The center O lies inside: segments to it are hidden.
    assert {"SO", "OM"} <= _dashed(canvas, "curve_seg")
    assert {"2 cm", "3 cm"} <= set(_texts(canvas))


def test_hidden_edges_of_a_box_and_its_vectors() -> None:
    canvas = render_ir(_ir(BOX))
    assert _dashed(canvas, "curve_edge") == {"AD", "CD", "DDp"}
    assert "AC" in _dashed(canvas, "curve_seg")  # the diagonal of the hidden base
    arrows = [
        e for e in canvas.elements if isinstance(e, SegmentElement) and e.arrow_end
    ]
    assert [(a.from_point, a.to_point) for a in arrows] == [
        ("p_A", "p_B"),
        ("p_A", "p_Cp"),
    ]


def test_feet_and_centroids_are_computed_in_space() -> None:
    from app.services.figure_ir.render_solid import build_solid

    figure = _ir(
        {
            "kind": "solid",
            "solid": {
                "kind": "pyramid",
                "base": "equilateral_triangle",
                "base_vertices": ["A", "B", "C"],
                "apex": "S",
                "foot": "O",
                "height": 4,
                "lengths": [{"edge": "AB", "value": 6}],
                "points": [{"name": "H", "kind": "foot", "of": ["O", "S", "A"]}],
            },
        }
    ).solid
    points, _ = build_solid(figure)  # type: ignore[arg-type]
    o, s, a, h = points["O"], points["S"], points["A"], points["H"]
    # O is the centroid of the base, below S; OH is perpendicular to SA.
    assert o[2] == 0 and s[:2] == pytest.approx(o[:2])
    sa = tuple(a[i] - s[i] for i in range(3))
    oh = tuple(h[i] - o[i] for i in range(3))
    assert sum(sa[i] * oh[i] for i in range(3)) == pytest.approx(0, abs=1e-9)


def test_parallelogram_pyramid_keeps_lateral_edges_and_height_apart() -> None:
    """S.ABCD on a parallelogram base: SB, SO and SD are drawn clearly apart, not on one line."""
    import math

    from app.services.figure_ir.render_solid import _build_for_view, project

    figure = _ir(
        {
            "kind": "solid",
            "solid": {
                "kind": "pyramid",
                "base": "parallelogram",
                "base_vertices": ["A", "B", "C", "D"],
                "apex": "S",
                "foot": "O",
                "points": [
                    {"name": "M", "kind": "midpoint", "of": ["A", "B"]},
                    {"name": "N", "kind": "on_segment", "of": ["S", "D"], "ratio": 0.4},
                ],
                "segments": ["MC", "NC"],
            },
        }
    ).solid
    points, _ = _build_for_view(figure)  # type: ignore[arg-type]
    flat = {name: project(p) for name, p in points.items()}
    s = flat["S"]

    def direction(name: str) -> float:
        x, y = flat[name]
        return math.degrees(math.atan2(y - s[1], x - s[0]))

    angles = sorted(direction(n) for n in ("B", "O", "D"))
    assert min(b - a for a, b in zip(angles, angles[1:], strict=False)) > 4
    # AB stays the front edge, drawn horizontally.
    assert flat["A"][1] == pytest.approx(flat["B"][1])


def test_midpoints_get_equal_marks_on_both_halves() -> None:
    """M midpoint of SC: one stroke on SM and on MC; a second midpoint gets two strokes."""
    canvas = render_ir(
        _ir(
            {
                "kind": "solid",
                "solid": {
                    "kind": "pyramid",
                    "base": "square",
                    "base_vertices": ["A", "B", "C", "D"],
                    "apex": "S",
                    "apex_over": "vertex",
                    "apex_ref": "A",
                    "points": [
                        {"name": "M", "kind": "midpoint", "of": ["S", "C"]},
                        {"name": "K", "kind": "midpoint", "of": ["A", "D"]},
                        {"name": "O", "kind": "center"},
                        {
                            "name": "E",
                            "kind": "midpoint",
                            "of": ["S", "O"],
                        },  # SO is not drawn
                    ],
                },
            }
        )
    )
    marks = [e.id for e in canvas.elements if e.id.startswith("curve_equal_")]
    assert sum(m.startswith("curve_equal_M") for m in marks) == 2  # 1 stroke × 2 halves
    assert (
        sum(m.startswith("curve_equal_K") for m in marks) == 4
    )  # 2 strokes × 2 halves
    assert not any(m.startswith("curve_equal_E") for m in marks)


def test_solid_checks_refuse_unknown_points() -> None:
    bad = _ir(
        {
            "kind": "solid",
            "solid": {
                "kind": "pyramid",
                "base": "square",
                "base_vertices": ["A", "B", "C", "D"],
                "segments": ["SK"],
            },
        }
    )
    assert any("SK" in item for item in problems(bad))


# --- Grade 10, chapters IV (vectors) and VIII (coordinates, conics) -------------------------


def test_vector_diagram_without_axes() -> None:
    canvas = render_ir(
        _ir(
            {
                "kind": "oxy",
                "oxy": {
                    "axes": False,
                    "points": [
                        {"name": n, "x": x, "y": y}
                        for n, x, y in (
                            ("A", 0, 0),
                            ("B", 4, 0),
                            ("C", 5, 3),
                            ("D", 1, 3),
                        )
                    ],
                    "polygons": ["ABCD"],
                    "vectors": ["AB", "AD"],
                },
            }
        )
    )
    assert not any(e.id.startswith("curve_axis") for e in canvas.elements)
    assert (
        sum(isinstance(e, SegmentElement) and e.arrow_end for e in canvas.elements) == 2
    )


def test_lines_circles_and_conics_in_oxy() -> None:
    canvas = render_ir(
        _ir(
            {
                "kind": "oxy",
                "oxy": {
                    "points": [{"name": "A", "x": 1, "y": 2}],
                    "lines": [{"name": "d", "a": 1, "b": -1, "c": 1}],
                    "circles": [
                        {"name": "C", "cx": 1, "cy": -1, "r": 3, "center_name": "I"}
                    ],
                    "conics": [
                        {"kind": "ellipse", "name": "E", "a": 5, "b": 3, "foci": True}
                    ],
                },
            }
        )
    )
    assert {"A", "I", "F1", "F2"} <= set(canvas.points)
    # Foci of x²/25 + y²/9 = 1 are (±4; 0): symmetric about the y-axis.
    (x1, y1), (x2, y2) = canvas.points["F1"], canvas.points["F2"]
    origin_x = (x1 + x2) / 2
    assert y1 == pytest.approx(y2)
    assert "(E)" in _texts(canvas) and "(C)" in _texts(canvas)
    # No axis number is written on top of a focus.
    ticks = [(e.x, e.y) for e in canvas.elements if e.id.startswith("lbl_tick")]
    for focus in (canvas.points["F1"], canvas.points["F2"]):
        assert all(abs(x - focus[0]) + abs(y - focus[1]) > 14 for x, y in ticks)
    assert origin_x > 0


def test_hyperbola_has_asymptotes() -> None:
    canvas = render_ir(
        _ir(
            {
                "kind": "oxy",
                "oxy": {"conics": [{"kind": "hyperbola", "name": "H", "a": 2, "b": 1}]},
            }
        )
    )
    assert any(
        e.id.startswith("curve_asymptote") and e.style == "dashed"
        for e in canvas.elements
        if isinstance(e, PolylineElement)
    )


# --- Grade 12, chapters II and V: Oxyz ------------------------------------------------------


def test_oxyz_plane_by_intercepts_and_sphere() -> None:
    plane = render_ir(
        _ir(
            {
                "kind": "oxyz",
                "oxyz": {
                    "points": [
                        {"name": "A", "x": 2, "y": 0, "z": 0},
                        {"name": "B", "x": 0, "y": 3, "z": 0},
                        {"name": "C", "x": 0, "y": 0, "z": 4},
                    ],
                    "planes": [{"name": "P", "a": 6, "b": 4, "c": 3, "d": -12}],
                },
            }
        )
    )
    assert {"x", "y", "z", "O", "(P)"} <= set(_texts(plane))
    sphere = render_ir(
        _ir(
            {
                "kind": "oxyz",
                "oxyz": {
                    "spheres": [
                        {
                            "name": "S",
                            "cx": 1,
                            "cy": 2,
                            "cz": 2,
                            "r": 2,
                            "center_name": "I",
                        }
                    ],
                    "points": [{"name": "M", "x": 3, "y": 4, "z": 1}],
                    "segments": ["IM"],
                },
            }
        )
    )
    assert {"I", "M"} <= set(sphere.points)
    assert any(e.id.startswith("curve_segment") for e in sphere.elements)


# --- Grade 12, chapter IV: areas and volumes by integrals -----------------------------------


def test_area_between_two_graphs_is_hatched() -> None:
    canvas = render_ir(
        _ir(
            {
                "kind": "graph",
                "graph": {
                    "functions": [
                        {"name": "P", "expr": "x^2"},
                        {"name": "d", "expr": "x+2"},
                    ],
                    "shade": {"upper": 1, "lower": 0, "from_x": -1, "to_x": 2},
                },
            }
        )
    )
    hatch = [
        e
        for e in canvas.elements
        if isinstance(e, PolylineElement) and e.id.startswith("curve_hatch")
    ]
    assert len(hatch) > 10
    xs = [x for e in hatch for x, _ in e.points]
    left, right = canvas_x(canvas, -1), canvas_x(canvas, 2)
    assert min(xs) >= left - 1 and max(xs) <= right + 1


def canvas_x(canvas, value: float) -> float:  # type: ignore[no-untyped-def]
    """Canvas x of a bound, read from its label."""
    label = next(
        e
        for e in canvas.elements
        if hasattr(e, "text") and e.text == f"{value:g}".replace(".", ",")
    )
    return label.x


def test_graph_expressions_are_parsed_safely() -> None:
    f = compile_expression("2sin(x) + ln(x)")
    assert f is not None and f(1.0) == pytest.approx(2 * 0.8414709848, rel=1e-6)
    assert compile_expression("__import__('os')") is None
    g = compile_expression("1/x")
    assert g is not None and g(0.0) is None


# --- Codec, checks and the pipeline -------------------------------------------------------


def test_codec_round_trip_and_readable_summary() -> None:
    ir = _ir(FUNNEL_RING_BAND)
    text = encode(ir)
    assert MARKER in text and decode(text) == ir
    assert "hình trụ" in summary_of(text) and MARKER not in summary_of(text)
    assert decode("Cho hình trụ.") is None
    assert decode(f"x{MARKER}{{bad json") is None


def test_invented_numbers_are_found() -> None:
    ir = _ir(
        {
            "kind": "round",
            "round": {"bodies": [{"segments": [{"kind": "cylinder", "r": 3, "h": 7}]}]},
        }
    )
    assert invented(ir, "Hình trụ bán kính 3 cm, chiều cao 7 cm.") == []
    assert invented(ir, "Hình trụ bán kính 3 cm.")


@pytest.mark.parametrize(
    "data",
    [FUNNEL_RING_BAND, RECAST, PYRAMID, BOX],
    ids=["g9_funnel", "g9_recast", "g11_pyramid", "g11_box"],
)
async def test_every_family_goes_through_the_visual_pipeline(data: dict) -> None:
    result = await _pipeline(_ir(data))
    assert result.spec is not None, result.reason
    assert (
        result.problem_data is not None
        and result.problem_data.domain == "math.figure_ir"
    )
    rendered = NativeSvgRenderer().render(result.spec)
    assert rendered.is_successful
    names = {e.id for e in result.spec.elements if isinstance(e, PointElement)}
    assert {f"p_{o.id}" for o in result.problem_data.objects} <= names


async def test_taxonomy_of_described_figures() -> None:
    result = await _pipeline(_ir(PYRAMID))
    assert classify_visual(result.problem_data) == (VisualFamily.G9, VisualFamily.G8)  # type: ignore[arg-type]


async def test_a_broken_description_never_falls_back_to_the_wording() -> None:
    # The summary alone would match the round template; with a broken JSON nothing is drawn.
    text = f'Hình trụ bán kính 3 cm, cao 5 cm.\n{MARKER}{{"kind":"round"}}'
    evidence = parse_figure_ir_evidence(text)
    assert evidence.ir_json == "" and evidence.reason
    assert await figure_domain(text, QuestionKind.ESSAY) is None


async def test_plane_constructions_keep_their_grammar() -> None:
    example = FIGURE_FAMILIES["plane_geometry"].example
    assert await figure_domain(example, QuestionKind.ESSAY) == "math.plane_construction"


# --- Generation and editing -----------------------------------------------------------------


def test_only_generic_families_get_a_figure_ir_field() -> None:
    plane = FIGURE_FAMILIES["plane_geometry"]
    solid = FIGURE_FAMILIES["solid_geometry"]
    assert (
        figure_ir_kind(plane) is None
        and with_figure_ir_field(FigureSourceDraft, plane) is FigureSourceDraft
    )
    model = with_figure_ir_field(FigureSourceDraft, solid)
    assert "figure_ir" in model.model_fields and issubclass(model, FigureSourceDraft)


def test_attach_keeps_text_when_the_description_invents_numbers() -> None:
    family = FIGURE_FAMILIES["round_solid"]
    body = _ir(
        {
            "kind": "round",
            "round": {"bodies": [{"segments": [{"kind": "cylinder", "r": 3, "h": 9}]}]},
        }
    ).round
    text = "Một hình trụ có bán kính đáy 3 cm và chiều cao 9 cm."
    source, note = attach_figure_ir(text, body, family)
    assert note == "" and decode(source) is not None
    # Data role: the hidden data for the checker is the readable summary, never the JSON.
    assert MARKER not in with_figure_data("Tính thể tích.", source)
    assert stem_states_figure(
        "Một hình trụ có bán kính đáy 3 cm và chiều cao 9 cm. Tính thể tích.", source
    )
    source, note = attach_figure_ir("Một hình trụ có bán kính đáy 3 cm.", body, family)
    assert MARKER not in source and "9" in note


@pytest.mark.parametrize(
    ("topic", "chapter", "family"),
    [
        ("Hệ thức lượng trong tam giác vuông", None, "plane_geometry"),
        ("Góc nội tiếp", None, "plane_geometry"),
        ("Hình trụ và hình nón", None, "round_solid"),
        ("Giải tam giác", None, "plane_geometry"),
        ("Tích vô hướng của hai vectơ", None, "coordinate_plane"),
        ("Phương trình đường tròn", None, "coordinate_plane"),
        ("Ba đường conic", None, "coordinate_plane"),
        (
            "Vị trí tương đối giữa hai đường thẳng. Góc và khoảng cách",
            "Phương pháp tọa độ trong mặt phẳng",
            "coordinate_plane",
        ),
        ("Hai mặt phẳng song song", None, "solid_geometry"),
        ("Góc nhị diện", None, "solid_geometry"),
        (
            "Hai đường thẳng vuông góc",
            "Quan hệ vuông góc trong không gian",
            "solid_geometry",
        ),
        ("Phương trình mặt phẳng", None, "coordinate_space"),
        ("Phương trình mặt cầu", None, "coordinate_space"),
        ("Ứng dụng hình học của tích phân", None, "function_graph"),
        ("Thể tích khối tròn xoay", None, "function_graph"),
    ],
)
def test_chapter_topics_pick_their_family(
    topic: str, chapter: str | None, family: str
) -> None:
    slot = QuestionBlueprint.model_construct(topic=topic)
    found = _slot_family(slot, chapter)[1] if chapter else classify_topic(topic)[1]
    assert found == family
    assert found in FIGURE_FAMILIES


def test_kind_guess_for_editing() -> None:
    assert guess_kind("Cho hình chóp S.ABCD có đáy là hình vuông.") == "solid"
    assert guess_kind("Trong không gian Oxyz, cho mặt phẳng (P).") == "oxyz"
    assert (
        guess_kind("Tính diện tích hình phẳng giới hạn bởi y = x^2 và y = 2x.")
        == "graph"
    )
    assert guess_kind("Một cái phễu gồm hình trụ và hình nón.") == "round"
    assert guess_kind("Trong mặt phẳng Oxy, cho elip (E).") == "oxy"
    assert guess_kind("Cho đường tròn (O) và dây AB.") is None


class _FakeLLM:
    def __init__(self, body: dict | None) -> None:
        self.body, self.calls = body, 0

    async def create_structured_completion(self, messages, response_model, model=None, temperature=0.0):  # type: ignore[no-untyped-def]
        self.calls += 1
        return response_model.model_validate({"figure_ir": self.body})


def _snapshot(stem: str) -> FinalQuestionSnapshot:
    return FinalQuestionSnapshot(
        job_id="j",
        sequence=1,
        question_type="essay",
        stem=stem,
        final_answer="1",
        verification_status="passed",
        snapshot_hash="h",
    )


PYRAMID_STEM = (
    "Cho hình chóp S.ABCD có đáy ABCD là hình chữ nhật, AB = 4, AD = 3. Hình chiếu vuông góc của S "
    "lên đáy là trung điểm H của AB. Gọi K là hình chiếu của H trên SD (xem hình vẽ). Tính HK."
)
PYRAMID_BODY = {
    "kind": "pyramid",
    "base": "rectangle",
    "base_vertices": ["A", "B", "C", "D"],
    "apex": "S",
    "apex_over": "midpoint",
    "apex_ref": "AB",
    "foot": "H",
    "lengths": [{"edge": "AB", "value": 4}, {"edge": "AD", "value": 3}],
    "points": [{"name": "K", "kind": "foot", "of": ["H", "S", "D"]}],
    "segments": ["HK"],
}


async def test_describer_accepts_a_faithful_description() -> None:
    llm = _FakeLLM(PYRAMID_BODY)
    text = await LlmFigureDescriber(llm).rewrite(
        _snapshot(PYRAMID_STEM), VisualPolicy.REQUIRED
    )
    assert text is not None and decode(text) is not None and llm.calls == 1


async def test_describer_refuses_invented_numbers_and_skips_drawn_figures() -> None:
    invented_body = {**PYRAMID_BODY, "height": 7}
    assert (
        await LlmFigureDescriber(_FakeLLM(invented_body)).rewrite(
            _snapshot(PYRAMID_STEM), VisualPolicy.REQUIRED
        )
        is None
    )
    llm = _FakeLLM(PYRAMID_BODY)
    drawn = "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC."
    assert (
        await LlmFigureDescriber(llm).rewrite(_snapshot(drawn), VisualPolicy.REQUIRED)
        is None
    )
    assert (
        await LlmFigureDescriber(llm).rewrite(_snapshot(PYRAMID_STEM), VisualPolicy.OFF)
        is None
    )
    assert llm.calls == 0


async def test_chain_uses_the_first_accepted_rewrite() -> None:
    class _None:
        async def rewrite(self, snapshot, policy):  # type: ignore[no-untyped-def]
            return None

    chain = ChainedRewriter(_None(), LlmFigureDescriber(_FakeLLM(PYRAMID_BODY)))
    assert (
        decode(await chain.rewrite(_snapshot(PYRAMID_STEM), VisualPolicy.REQUIRED))
        is not None
    )
    assert "figure_ir" in draft_model("solid").model_fields


async def test_editor_reports_why_a_description_cannot_be_drawn() -> None:
    from app.services.exam_import.question_editor import (
        _figure_ir_kind,
        _undrawable_reason,
    )

    bad = encode(
        _ir(
            {
                "kind": "solid",
                "solid": {
                    "kind": "pyramid",
                    "base": "square",
                    "base_vertices": ["A", "B", "C", "D"],
                    "segments": ["SK"],
                },
            }
        )
    )
    assert "SK" in (await _undrawable_reason(bad, QuestionKind.ESSAY) or "")
    assert await _undrawable_reason(encode(_ir(PYRAMID)), QuestionKind.ESSAY) is None
    assert _figure_ir_kind(PYRAMID_STEM, "") == "solid"
    assert _figure_ir_kind("Cho đường tròn (O), dây AB.", "") is None
    assert _figure_ir_kind("Tính thể tích.", encode(_ir(RECAST))) == "round"
