"""Independent mathematical and geometric oracles for catalog schematic geometry cases."""

from pathlib import Path

import pytest
from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    SegmentElement,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus
from app.services.stem_visual.templates.schematic import parse_schematic_evidence
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer
from tools.acceptance_catalog_eval import _snapshot, load_cases

CASES = {
    "T10-C04-B07-L1": "directed_parallelogram",
    "T10-C09-B27-L3": "checkerboard_4x4",
    "T10-C09-B26-L3": "grid_2x3",
    "T10-C08-B23-L3": "tree_letters_digits_3x2",
    "T10-C09-B26-L1": "tree_coin_die_2x6",
    "T11-C02-B06-L1": "staircase_tiles_2_4_6_8",
    "T11-C02-B06-L3": "square",
    "T11-C02-B07-L1": "square",
    "T11-C02-B07-L3": "rectangle",
    "T11-C04-B14-L1": "parallelogram",
    "T11-C05-B15-L3": "square",
    "T12-C01-B05-L1": "perimeter_rectangle_20",
    "T12-C01-B05-L3": "open_box_net_20_12",
}


def _case(test_id: str):
    cases = load_cases(Path("docs/acceptance_catalog.md"))
    return next(c for c in cases if c["test_id"] == test_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", list(CASES))
async def test_schematic_catalog_oracles(test_id: str):
    expected_kind = CASES[test_id]
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data is not None
    assert result.problem_data.domain == "math.schematic_geometry"
    assert result.problem_data.schematic_kind == expected_kind
    assert len(result.spec.elements) > 0
    if test_id == "T10-C04-B07-L1":
        arrows = {
            (item.from_point, item.to_point)
            for item in result.spec.elements
            if isinstance(item, SegmentElement) and item.arrow_end
        }
        assert {
            ("p_A", "p_vector_AB_tip"),
            ("p_D", "p_vector_DC_tip"),
        } <= arrows
    expected_cells = {
        "T10-C09-B26-L3": 6,
        "T10-C09-B27-L3": 16,
        "T11-C02-B06-L1": 20,
    }
    if test_id in expected_cells:
        cells = [
            item
            for item in result.spec.elements
            if isinstance(item, PolylineElement) and item.id.startswith("cell_")
        ]
        assert len(cells) == expected_cells[test_id]
    if test_id == "T12-C01-B05-L1":
        labels = {
            item.text for item in result.spec.elements if isinstance(item, LabelElement)
        }
        assert {"x", "10-x"} <= labels
    if test_id == "T12-C01-B05-L3":
        ids = {item.id for item in result.spec.elements}
        assert {
            "curve_net_outline",
            "curve_box_rim",
            "curve_box_front",
            "curve_box_right",
        } <= ids
        assert (
            sum(item.startswith("curve_") and item.endswith("_cut") for item in ids)
            == 4
        )
    expected_leaves = {
        "T10-C08-B23-L3": 6,
        "T10-C09-B26-L1": 12,
    }
    if test_id in expected_leaves:
        leaves = [
            item
            for item in result.spec.elements
            if isinstance(item, PointElement)
            and item.id.startswith(("p_A", "p_B", "p_C", "p_N", "p_S"))
            and item.id[-1].isdigit()
        ]
        assert len(leaves) == expected_leaves[test_id]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("test_id", "row", "coefficients"),
    [
        ("T10-C08-B25-L1", 4, [1, 4, 6, 4, 1]),
        ("T10-C08-B25-L3", 6, [1, 6, 15, 20, 15, 6, 1]),
    ],
)
async def test_pascal_catalog_has_coefficients_not_point_ids(
    test_id, row, coefficients
):
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data.schematic_kind == f"pascal_triangle_{row}"
    labels = {
        item.id: item.text
        for item in result.spec.elements
        if isinstance(item, LabelElement)
    }
    assert [labels[f"lbl_P{row}{column}"] for column in range(row + 1)] == [
        str(value) for value in coefficients
    ]
    assert all(
        not item.visible
        for item in result.spec.elements
        if isinstance(item, PointElement)
    )
    assert any(
        isinstance(item, PolylineElement) and item.id == "outline_pascal_row"
        for item in result.spec.elements
    )
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    reports = StrictTriangleSvgVerifier().verify_output(
        _snapshot(case_data["request"], 1),
        result.problem_data,
        result.requirement,
        result.spec,
        rendered,
    )
    assert {report.gate_id: report.passed for report in reports} == {
        "G7": True,
        "G8": True,
        "G9": True,
    }


@pytest.mark.parametrize(
    "stem",
    ["Vẽ tam giác Pascal không nêu hàng cuối.", "Vẽ tam giác Pascal tới hàng 20."],
)
def test_pascal_requires_bounded_explicit_row(stem):
    assert (
        parse_schematic_evidence(stem).match_status == TemplateMatchStatus.UNSUPPORTED
    )
