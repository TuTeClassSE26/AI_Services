"""Independent mathematical oracles for catalog general triangle and solid geometry cases."""

import json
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

TRIANGLE_SOLID_CASES = [
    "T10-C03-B06-L1",
    "T11-C07-B24-L1",
    "T11-C07-B24-L3",
    "T11-C07-B26-L3",
    "T11-C07-B27-L3",
    "T12-C02-B08-L3",
]


def _case(test_id: str):
    cases = load_cases(Path("docs/acceptance_catalog.md"))
    return next(c for c in cases if c["test_id"] == test_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", TRIANGLE_SOLID_CASES)
async def test_triangle_solid_catalog_oracles(test_id: str):
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data is not None
    assert len(result.spec.elements) > 0


def _solid(result) -> dict:
    assert result.problem_data.domain == "math.figure_ir"
    return json.loads(result.problem_data.figure_ir)["solid"]


def _screen(result) -> dict[str, PointElement]:
    return {
        item.id[2:]: item
        for item in result.spec.elements
        if isinstance(item, PointElement) and item.id.startswith("p_")
    }


def _lines(result) -> set[str]:
    return {
        item.id.removeprefix("curve_seg_")
        for item in result.spec.elements
        if isinstance(item, PolylineElement) and item.id.startswith("curve_seg_")
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("test_id", "features", "segments"),
    [
        ("T11-C04-B10-L1", {"M"}, {"CM", "DM"}),
        ("T11-C04-B10-L3", {"O"}, {"AC", "BD", "SO"}),
        ("T11-C04-B11-L1", {"M", "N"}, {"MN"}),
        ("T11-C04-B11-L3", {"M", "N"}, {"MN"}),
        ("T11-C04-B12-L1", {"M", "N"}, {"MN"}),
        ("T11-C04-B12-L3", {"M", "N"}, {"MN"}),
        ("T11-C04-B13-L1", {"M", "N", "P"}, {"MN", "NP", "PM"}),
    ],
)
async def test_explicit_solid_features(
    test_id: str, features: set[str], segments: set[str]
):
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    points = _screen(result)
    assert features <= points.keys()
    drawn = _lines(result)
    assert all(seg in drawn or seg[::-1] in drawn for seg in segments), drawn
    for point in _solid(result)["points"]:
        if point["kind"] == "midpoint":
            # The oblique projection keeps midpoints: M lies halfway on the screen too.
            start, end = (points[name] for name in point["of"])
            assert points[point["name"]].x == pytest.approx(
                (start.x + end.x) / 2, abs=0.02
            )
            assert points[point["name"]].y == pytest.approx(
                (start.y + end.y) / 2, abs=0.02
            )
    if test_id == "T11-C04-B10-L1":
        # "Tứ diện ABCD": A stands above the face BCD.
        assert points["A"].y < min(points[name].y for name in "BCD")


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", ["T11-C07-B23-L3", "T11-C07-B24-L3"])
async def test_solid_height_uses_center_of_base(test_id: str):
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    points = _screen(result)
    assert points["S"].x == pytest.approx(points["O"].x, abs=0.02)
    assert "SO" in _lines(result)
    if test_id == "T11-C07-B24-L3":
        # The angle between SC and the base is read at C, along the projection OC.
        assert "OC" in _lines(result)
