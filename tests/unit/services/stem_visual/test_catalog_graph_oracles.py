"""Independent mathematical oracles for catalog graph and sign table cases."""

from pathlib import Path

import pytest
from app.schemas.stem_visual import (
    PointElement,
    PolylineElement,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.pipeline import StemVisualPipeline
from tools.acceptance_catalog_eval import _snapshot, load_cases

CASES = {
    "T10-C06-B15-L1": "math.function_graph",
    "T10-C06-B16-L1": "math.function_graph",
    "T10-C06-B17-L1": "math.sign_table",
    "T11-C05-B16-L1": "math.extended_graph",
    "T12-C04-B11-L1": "math.extended_graph",
}


def _case(test_id: str):
    cases = load_cases(Path("docs/acceptance_catalog.md"))
    return next(c for c in cases if c["test_id"] == test_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", list(CASES))
async def test_graph_catalog_oracles(test_id: str):
    expected_domain = CASES[test_id]
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data is not None
    assert result.problem_data.domain == expected_domain
    assert len(result.spec.elements) > 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("test_id", "critical_count", "table", "intersections"),
    [
        ("T12-C01-B01-L1", 2, True, 0),
        ("T12-C01-B01-L3", 3, True, 0),
        ("T12-C01-B02-L3", 2, False, 0),
        ("T12-C01-B04-L1", 2, True, 0),
        ("T12-C01-B04-L3", 2, False, 3),
    ],
)
async def test_extended_graph_requested_features(
    test_id: str, critical_count: int, table: bool, intersections: int
):
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    ids = {item.id for item in result.spec.elements}
    assert sum(item.startswith("p_graph_critical_") for item in ids) == critical_count
    assert ("curve_table_top" in ids) is table
    assert (
        sum(item.startswith("p_graph_intersection_") for item in ids) == intersections
    )
    if intersections:
        assert any(item.startswith("curve_second_graph_") for item in ids)
    if test_id == "T12-C01-B02-L3":
        assert {"p_graph_endpoint_left", "p_graph_endpoint_right"} <= ids
        endpoints = {
            item.id: item
            for item in result.spec.elements
            if isinstance(item, PointElement)
            and item.id.startswith("p_graph_endpoint_")
        }
        graph = [
            item
            for item in result.spec.elements
            if isinstance(item, PolylineElement) and item.id.startswith("curve_graph_")
        ]
        assert graph
        assert (
            min(point[0] for curve in graph for point in curve.points)
            == endpoints["p_graph_endpoint_left"].x
        )
        assert (
            max(point[0] for curve in graph for point in curve.points)
            == endpoints["p_graph_endpoint_right"].x
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("test_id", "required"),
    [
        ("T11-C05-B16-L1", {"curve_hole_0"}),
        ("T12-C01-B03-L3", {"curve_asymptote_vertical_0", "curve_asymptote_linear"}),
        ("T10-C06-B15-L3", {"curve_second_graph_0"}),
        ("T11-C06-B19-L3", {"curve_second_graph_0"}),
    ],
)
async def test_other_graph_features(test_id: str, required: set[str]):
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert required <= {item.id for item in result.spec.elements}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("test_id", "required"),
    [
        (
            "T11-C09-B31-L1",
            {"curve_secant", "curve_tangent_0", "p_secant_A", "p_secant_B"},
        ),
        ("T11-C09-B31-L3", {"curve_tangent_0", "curve_normal_0"}),
        ("T11-C09-B32-L1", {"curve_tangent_0"}),
        ("T11-C09-B32-L3", {"curve_tangent_0", "curve_tangent_1"}),
        ("T11-C09-B33-L3", {"curve_tangent_0"}),
    ],
)
async def test_analytic_lines(test_id: str, required: set[str]):
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert required <= {item.id for item in result.spec.elements}
    if test_id == "T11-C09-B31-L3":
        lines = {
            item.id: item
            for item in result.spec.elements
            if isinstance(item, PolylineElement)
        }
        tangent = lines["curve_tangent_0"].points
        normal = lines["curve_normal_0"].points
        tangent_screen_slope = (tangent[1][1] - tangent[0][1]) / (
            tangent[1][0] - tangent[0][0]
        )
        normal_screen_slope = (normal[1][1] - normal[0][1]) / (
            normal[1][0] - normal[0][0]
        )
        assert tangent_screen_slope * normal_screen_slope < 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("test_id", "signed"),
    [
        ("T12-C04-B12-L1", False),
        ("T12-C04-B12-L3", True),
        ("T12-C04-B13-L1", False),
        ("T12-C04-B13-L3", False),
    ],
)
async def test_requested_graph_regions(test_id: str, signed: bool):
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    shades = [
        item for item in result.spec.elements if item.id.startswith("curve_shade_")
    ]
    assert shades
    if signed:
        assert any("positive" in item.id for item in shades)
        assert any("negative" in item.id for item in shades)
