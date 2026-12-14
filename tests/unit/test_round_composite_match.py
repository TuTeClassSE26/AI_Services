"""Funnel and ring solids, and the check that a round-solid figure matches its question."""

import asyncio
import json

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.assignment_generation.figure_first import family_level_rules
from app.services.assignment_generation.figures.catalog import FIGURE_FAMILIES
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.templates.round_schematic import (
    cone_position,
    figure_stem_mismatch,
    inside_cone_apex,
    round_composite_kind,
)

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)

FUNNEL_RING = (
    "Một chiếc phễu kim loại gồm hai phần: phần trên là một hình trụ có bán kính đáy 3 cm, "
    "chiều cao 5 cm; phần dưới là một hình nón có cùng bán kính đáy và chiều cao 4 cm. Người ta "
    "gắn thêm cho miệng trên của phễu một vành trụ mỏng, bán kính ngoài 4 cm, chiều cao 2 cm."
)
TOWER = (
    "Một tháp nước gồm phần thân là hình trụ, phần mái là hình nón đặt trên hình trụ."
)


@pytest.mark.parametrize(
    ("stem", "kind"),
    [
        (FUNNEL_RING, "funnel_ring"),
        ("Một chiếc phễu gồm hình trụ và hình nón ở phía dưới.", "funnel"),
        (TOWER, "cylinder_cone"),
        (TOWER + " Quanh chân tháp có một vành trụ.", "cylinder_cone_ring"),
        ("Một chiếc cốc hình trụ, miệng cốc có một vành trụ.", "cylinder_ring"),
        ("Một khối gỗ hình trụ bị khoét một hình nón bên trong.", "cone_in_cylinder"),
    ],
)
def test_composite_kind(stem: str, kind: str) -> None:
    assert round_composite_kind(stem) == kind


def test_cone_position() -> None:
    assert cone_position(FUNNEL_RING) == "below"
    assert cone_position(TOWER) == "above"
    assert cone_position("Một vật gồm hình trụ và hình nón.") is None


@pytest.mark.parametrize(
    "stem", [FUNNEL_RING, TOWER + " Quanh chân tháp có một vành trụ."]
)
def test_ring_solids_are_drawn(stem: str) -> None:
    result = asyncio.run(
        StemVisualPipeline().run_pipeline(
            make_snapshot(stem), policy=VisualPolicy.REQUIRED
        )
    )
    assert result.status == VisualStatus.SPEC_GENERATED


def test_a_tower_figure_does_not_fit_a_funnel_question() -> None:
    reason = figure_stem_mismatch(FUNNEL_RING, TOWER)
    assert "vành trụ" in reason
    funnel = "Một chiếc phễu gồm phần trên là hình trụ, phần dưới là hình nón."
    assert "ngược chiều" in figure_stem_mismatch(funnel, TOWER)
    assert figure_stem_mismatch(FUNNEL_RING, FUNNEL_RING) == ""
    # Other figures are not checked.
    assert figure_stem_mismatch(FUNNEL_RING, "Cho tam giác ABC vuông tại A.") == ""


def test_round_solid_rules_ask_for_a_single_reading() -> None:
    from app.schemas.assignment_generation import QuestionBlueprint  # noqa: PLC0415

    fields = QuestionBlueprint.model_fields
    assert "difficulty" in fields
    family = FIGURE_FAMILIES["round_solid"]
    blueprint = QuestionBlueprint.model_construct(
        difficulty=type("D", (), {"value": "medium"})()
    )
    rules = family_level_rules(family, blueprint)
    assert "chiều đặt" in rules and "mặt nào" in rules


RECAST = (
    "Một khối kim loại gồm một quả cầu bán kính R = 5 cm được nung chảy hoàn toàn để đúc thành "
    "một chiếc cốc không nắp dạng hình trụ có bán kính đáy 3 cm. Trên miệng cốc, người ta gắn "
    "một vành trang trí mỏng có dạng đường tròn trùng với đường tròn miệng cốc."
)


@pytest.mark.parametrize(
    ("stem", "kind"),
    [
        (RECAST, "recast_sphere_cylinder_ring"),
        (
            "Nung chảy một khối hình trụ để đúc thành một khối hình nón.",
            "recast_cylinder_cone",
        ),
        (
            "Một nửa hình cầu bằng sáp được nấu chảy rồi đúc thành nến hình trụ.",
            "recast_hemisphere_cylinder",
        ),
    ],
)
def test_recast_kinds_are_drawn(stem: str, kind: str) -> None:
    assert round_composite_kind(stem) == kind
    result = asyncio.run(
        StemVisualPipeline().run_pipeline(
            make_snapshot(stem), policy=VisualPolicy.REQUIRED
        )
    )
    assert result.status == VisualStatus.SPEC_GENERATED


def test_a_lone_sphere_does_not_fit_a_recast_question() -> None:
    assert "hình trụ" in figure_stem_mismatch(RECAST, "Một quả cầu bán kính R = 5 cm.")
    swapped = "Nung chảy một khối hình trụ để đúc thành một quả cầu."
    assert figure_stem_mismatch(
        RECAST.replace(
            " Trên miệng cốc, người ta gắn một vành trang trí mỏng có dạng đường tròn trùng với đường tròn miệng cốc.",
            "",
        ),
        swapped,
    )


def test_lengths_belong_to_the_solid_that_introduces_them() -> None:
    from app.services.stem_visual.templates.round_schematic import round_dimensions

    stem = (
        "Một chiếc phễu gồm ba phần: phần giữa là một hình trụ có bán kính đáy $3$ cm, chiều cao "
        "$5$ cm; phần dưới là một hình nón có cùng bán kính đáy $3$ cm và chiều cao $4$ cm; phần "
        "trên là một vành trụ mỏng, cùng trục với hình trụ, có bán kính ngoài $4$ cm, bán kính "
        "trong $3$ cm và chiều cao $2$ cm. Người ta quấn quanh hình trụ một dải kim loại cao $2$ cm."
    )
    assert dict(round_dimensions(stem)) == {
        "cylinder.r": "3 cm",
        "cylinder.h": "5 cm",
        "cone.r": "3 cm",
        "cone.h": "4 cm",
        "ring.r_out": "4 cm",
        "ring.r_in": "3 cm",
        "ring.h": "2 cm",
        # The strip's own length, written beside it.
        "band.h": "2 cm",
    }
    recast = r"Một quả cầu bán kính $R = 5\text{ cm}$ được nung chảy để đúc thành một khối hình nón có bán kính đáy $3\text{ cm}$."
    assert dict(round_dimensions(recast)) == {"sphere.r": "5 cm", "cone.r": "3 cm"}
    tower = "Một tháp nước gồm phần thân là hình trụ có bán kính đáy r = 3 m, chiều cao h = 8 m."
    assert dict(round_dimensions(tower)) == {"cylinder.r": "3 m", "cylinder.h": "8 m"}


def _run(stem: str):
    return asyncio.run(
        StemVisualPipeline().run_pipeline(
            make_snapshot(stem), policy=VisualPolicy.REQUIRED
        )
    )


def _labels(result) -> list[str]:
    return sorted(e.text for e in result.spec.elements if e.id.startswith("lbl_dim"))


def _stack(result) -> list[str]:
    body = json.loads(result.problem_data.figure_ir)["round"]["bodies"][0]
    return [segment["kind"] for segment in body["segments"]]


def test_given_lengths_are_written_on_the_figure() -> None:
    result = _run(FUNNEL_RING)
    assert _stack(result) == ["cylinder", "cone"]
    # The cone's radius is the cylinder's: written once.
    assert _labels(result) == ["2 cm", "3 cm", "4 cm", "4 cm", "5 cm"]
    assert not _labels(_run(TOWER))


FUNNEL_BAND = (
    "Một chiếc phễu kim loại gồm ba phần: phần giữa là một hình trụ có bán kính đáy $3$ cm, chiều "
    "cao $5$ cm; phần dưới là một hình nón có cùng bán kính đáy $3$ cm và chiều cao $4$ cm, đỉnh "
    "chúc xuống dưới; phần trên là một vành trụ mỏng, cùng trục với hình trụ, có bán kính ngoài "
    "$4$ cm, bán kính trong $3$ cm và chiều cao $2$ cm, mép dưới của vành trụ trùng với miệng trên "
    "của hình trụ. Người ta quấn quanh mặt ngoài của phần hình trụ một dải kim loại mỏng hình chữ "
    "nhật cao $2$ cm; mép trên của dải cách miệng trên của hình trụ $1$ cm."
)


@pytest.mark.parametrize(
    ("stem", "kind"),
    [
        (FUNNEL_BAND, "funnel_ring_above_band"),
        (
            "Một lon hình trụ, quanh thân lon dán một nhãn giấy cao 8 cm.",
            "cylinder_band",
        ),
        (
            "Một cốc hình trụ, mép dưới của vành trụ trùng với miệng cốc.",
            "cylinder_ring_above",
        ),
        ("Một cốc hình trụ, một vành trụ ôm khít miệng cốc.", "cylinder_ring"),
    ],
)
def test_standing_rings_and_bands_are_drawn(stem: str, kind: str) -> None:
    assert round_composite_kind(stem) == kind
    result = _run(stem)
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data.domain == "math.figure_ir"
    body = json.loads(result.problem_data.figure_ir)["round"]["bodies"][0]
    # A ring standing on the mouth is in the stack; a hugging ring or a band wraps the wall.
    assert ("ring" in _stack(result)) == ("_above" in kind)
    collars = {collar["kind"] for collar in body["collars"]}
    assert ("band" in collars) == kind.endswith("_band")
    assert ("ring" in collars) == (kind == "cylinder_ring")


def test_the_band_and_ring_place_are_checked_and_labelled() -> None:
    hugging = "Một chiếc phễu gồm phần trên là hình trụ, phần dưới là hình nón; miệng phễu có một vành trụ."
    assert "dải" in figure_stem_mismatch(
        FUNNEL_BAND, hugging + " Quanh thân có một dải."
    ) or (
        "vị trí"
        in figure_stem_mismatch(FUNNEL_BAND, hugging + " Quanh thân có một dải.")
    )
    assert "dải" in figure_stem_mismatch(
        FUNNEL_BAND,
        hugging.replace("vành trụ", "vành trụ, mép dưới của vành trùng với miệng"),
    )
    result = _run(FUNNEL_BAND)
    labels = {e.id: e.text for e in result.spec.elements if e.id.startswith("lbl_dim")}
    assert labels["lbl_dim_band"] == "2 cm" and labels["lbl_dim_gap"] == "1 cm"
    assert {"4 cm", "5 cm"} <= set(labels.values())


# "Ống trụ" here is just the cylinder the funnel fits in, not a hollow ring around it.
FUNNEL_IN_TUBE = (
    "Một chiếc phễu lọc bằng kim loại được đặt vừa khít bên trong một ống trụ minh họa bên. "
    "Ống trụ có bán kính đáy $6\\text{ cm}$ và chiều cao $8\\text{ cm}$. Bên trong nó là một "
    "khối nón có bán kính đáy cũng bằng $6\\text{ cm}$, chiều cao $8\\text{ cm}$, đỉnh nón "
    "chúc xuống dưới. Hỏi thể tích phần không gian còn lại bên trong ống trụ nhưng ở ngoài "
    "khối nón bằng bao nhiêu?"
)


def _described(stem: str) -> str:
    """The figure source the round wording reader writes for ``stem``."""
    from app.services.figure_ir.codec import encode
    from app.services.figure_ir.models import FigureIR
    from app.services.stem_visual.templates.round_wording import parse_round_evidence

    evidence = parse_round_evidence(stem)
    assert evidence.ir_json, evidence.reason
    return encode(FigureIR.model_validate(json.loads(evidence.ir_json)))


def _round_payload(figure_source: str) -> dict:
    from app.services.figure_ir.codec import decode

    ir = decode(figure_source)
    assert ir is not None and ir.round is not None
    return ir.round.model_dump(mode="json")


def test_a_tube_without_a_wall_is_the_cylinder() -> None:
    assert round_composite_kind(FUNNEL_IN_TUBE) == "cone_in_cylinder"
    assert (
        round_composite_kind(
            "Một cốc hình trụ, miệng cốc lồng thêm một ống trụ rỗng có bán kính ngoài 4 cm."
        )
        == "cylinder_ring"
    )


@pytest.mark.parametrize(
    ("stem", "apex"),
    [
        (FUNNEL_IN_TUBE, "down"),
        ("Hình nón nằm trong hình trụ, đỉnh nón trùng với tâm đáy dưới.", "down"),
        ("Hình nón có đỉnh là tâm đáy trên và đáy là đáy dưới của hình trụ.", "up"),
        ("Một khối gỗ hình trụ bị khoét một hình nón bên trong.", "up"),
    ],
)
def test_inside_cone_apex(stem: str, apex: str) -> None:
    assert inside_cone_apex(stem) == apex


def test_a_cone_inside_a_tube_points_the_way_the_stem_says() -> None:
    bodies = _round_payload(_described(FUNNEL_IN_TUBE))["bodies"]
    cone = bodies[1]["segments"][0]
    assert cone["kind"] == "cone" and cone["apex"] == "down"
    assert figure_stem_mismatch(FUNNEL_IN_TUBE, _described(FUNNEL_IN_TUBE)) == ""


def test_the_guard_rejects_only_clear_contradictions() -> None:
    from app.services.figure_ir.codec import encode
    from app.services.figure_ir.models import FigureIR

    def source(payload: dict) -> str:
        return encode(FigureIR.model_validate({"kind": "round", "round": payload}))

    good = _round_payload(_described(FUNNEL_IN_TUBE))
    # The cone drawn upright although the stem turns it down.
    flipped = json.loads(json.dumps(good))
    flipped["bodies"][1]["segments"][0]["apex"] = "up"
    assert "ngược chiều" in figure_stem_mismatch(FUNNEL_IN_TUBE, source(flipped))
    # A sphere instead of the cone: a solid the stem names is missing.
    swapped = json.loads(json.dumps(good))
    swapped["bodies"][1]["segments"][0] = {"kind": "sphere", "r": 6.0}
    assert "thiếu hình nón" in figure_stem_mismatch(FUNNEL_IN_TUBE, source(swapped))
    # A ring the stem never names is invented.
    ringed = json.loads(json.dumps(good))
    ringed["bodies"][0]["collars"] = [{"kind": "ring", "on": 0, "from_top": 0.0}]
    assert "thừa vành trụ" in figure_stem_mismatch(FUNNEL_IN_TUBE, source(ringed))
    # A ring is read from loose wording: leaving it out is not a contradiction.
    cup = "Một chiếc cốc hình trụ bán kính 3 cm, cao 8 cm, miệng cốc có một vành trụ."
    plain_cup = _described("Một chiếc cốc hình trụ bán kính 3 cm, cao 8 cm.")
    assert figure_stem_mismatch(cup, plain_cup) == ""


@pytest.mark.parametrize("policy", [VisualPolicy.AUTO, VisualPolicy.REQUIRED])
def test_a_funnel_in_a_tube_is_drawn(policy: VisualPolicy) -> None:
    # "Minh họa bên" points to a supplied figure, so AUTO draws it too.
    result = asyncio.run(
        StemVisualPipeline().run_pipeline(make_snapshot(FUNNEL_IN_TUBE), policy=policy)
    )
    assert result.status == VisualStatus.SPEC_GENERATED
