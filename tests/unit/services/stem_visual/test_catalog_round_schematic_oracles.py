"""Independent mathematical oracles for catalog round schematic cases (unit circle & sphere)."""

from pathlib import Path

import pytest
from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.pipeline import StemVisualPipeline
from tools.acceptance_catalog_eval import _snapshot, load_cases

CASES = {
    "T10-C03-B05-L1": {
        "domain": "math.round_schematic",
        "kind": "unit_semicircle_projection",
        "angle": 120.0,
    },
    "T10-C09-B27-L1": {
        "domain": "math.round_schematic",
        "kind": "spinner_four_equal_sectors",
    },
    "T10-C03-B05-L3": {
        "domain": "math.round_schematic",
        "kind": "unit_circle_projection",
        "angle": 150.0,
    },
    "T12-C05-B17-L1": {
        "domain": "math.round_schematic",
        "kind": "sphere",
    },
    "T12-C05-B17-L3": {
        "domain": "math.round_schematic",
        "kind": "sphere",
    },
    "T10-C07-B21-L1": {
        "domain": "math.round_schematic",
        "kind": "circle",
    },
    "T11-C01-B01-L1": {
        "domain": "math.round_schematic",
        "kind": "unit_circle",
        "angle": 150.0,
    },
    "T11-C01-B01-L3": {
        "domain": "math.round_schematic",
        "kind": "unit_circle",
        "angle": (-60.0, 300.0),
    },
    "T11-C01-B02-L1": {
        "domain": "math.round_schematic",
        "kind": "unit_circle",
        "angle": (30.0, 60.0, 90.0),
    },
    "T11-C01-B02-L3": {
        "domain": "math.round_schematic",
        "kind": "unit_circle",
        "angle": (45.0, 30.0, 75.0),
    },
    "T11-C01-B04-L1": {
        "domain": "math.round_schematic",
        "kind": "unit_circle_sine_equation",
    },
}


def _case(test_id: str):
    cases = load_cases(Path("docs/acceptance_catalog.md"))
    return next(c for c in cases if c["test_id"] == test_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", list(CASES))
async def test_round_schematic_catalog_oracles(test_id: str):
    expected = CASES[test_id]
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data is not None
    assert result.problem_data.domain == expected["domain"]
    assert result.problem_data.schematic_kind == expected["kind"]
    if "angle" in expected:
        assert result.problem_data.unit_circle_angle == expected["angle"]
        angle_points = [
            item
            for item in result.spec.elements
            if isinstance(item, PointElement)
            and item.id.startswith("p_angle_")
            and not item.id.startswith("p_angle_arrow_")
        ]
        expected_count = (
            1
            if test_id == "T11-C01-B01-L3"
            else (len(expected["angle"]) if isinstance(expected["angle"], tuple) else 1)
        )
        assert len(angle_points) == expected_count
        if test_id == "T11-C01-B01-L3":
            arcs = [
                item
                for item in result.spec.elements
                if isinstance(item, PolylineElement)
                and item.id.startswith("curve_angle_")
            ]
            assert len(arcs) == 2
    if test_id == "T10-C03-B05-L3":
        points = {
            item.id: item
            for item in result.spec.elements
            if isinstance(item, PointElement)
        }
        projection = next(
            item
            for item in result.spec.elements
            if isinstance(item, PolylineElement) and item.id == "curve_projection_MH"
        )
        assert points["p_H"].label == "H"
        assert points["p_H"].x == points["p_angle_0"].x
        assert projection.points[-1] == (points["p_H"].x, points["p_H"].y)
    if test_id == "T10-C03-B05-L1":
        points = {
            item.id: item
            for item in result.spec.elements
            if isinstance(item, PointElement)
        }
        arc = next(
            item
            for item in result.spec.elements
            if isinstance(item, PolylineElement) and item.id == "curve_circle"
        )
        assert all(y <= points["p_O"].y for _, y in arc.points)
        assert points["p_H"].x == points["p_angle_0"].x
        assert points["p_H"].x < points["p_O"].x
    if test_id == "T10-C09-B27-L1":
        labels = {
            item.text
            for item in result.spec.elements
            if isinstance(item, LabelElement) and item.id.startswith("lbl_sector_")
        }
        assert labels == {"1", "2", "3", "4"}
    if test_id == "T11-C01-B04-L1":
        element_ids = {item.id for item in result.spec.elements}
        assert {"curve_line_y_half", "p_M1", "p_M2"} <= element_ids
        for item in result.spec.elements:
            if isinstance(item, LabelElement):
                assert (
                    "pi/6" not in item.text.lower() and "5pi/6" not in item.text.lower()
                )
                assert "π/6" not in item.text and "5π/6" not in item.text
    if test_id == "T12-C05-B17-L1":
        assert result.problem_data.sphere_data == (1.0, 2.0, 3.0, 4.0, None)
        assert any(
            isinstance(item, PointElement) and item.id == "p_I" and item.label == "I"
            for item in result.spec.elements
        )
    if test_id == "T12-C05-B17-L3":
        assert result.problem_data.sphere_data == (0.0, 0.0, 0.0, 5.0, 3.0)
        assert {"curve_section_front", "curve_section_back"} <= {
            item.id for item in result.spec.elements
        }


@pytest.mark.asyncio
async def test_triangle_with_lines_is_not_drawn_as_a_bare_circle():
    """T10-C03-B06-L3 used to render only a default circle; it must show the whole triangle."""
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(_case("T10-C03-B06-L3")["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data.domain == "math.plane_construction"
    labels = {e.text for e in result.spec.elements if isinstance(e, LabelElement)}
    assert {"A", "B", "C", "H", "M"} <= labels
    assert not any("12" in text for text in labels)  # AH is the unknown


@pytest.mark.asyncio
async def test_construction_step_that_cannot_be_drawn_is_unsupported_not_a_bare_circle():
    stem = "Cho đường tròn (O; 5 cm). Vẽ hình xoắn ốc Archimedes quanh tâm O."
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(stem, 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.UNSUPPORTED
