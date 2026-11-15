"""Independent mathematical oracles for catalog general triangle and solid geometry cases."""

from pathlib import Path

import pytest
from app.schemas.stem_visual import (
    PointElement,
    SegmentElement,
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
    points = {
        item.id[2:]: item
        for item in result.spec.elements
        if isinstance(item, PointElement) and item.id.startswith("p_")
    }
    assert features <= points.keys()
    assert segments <= {
        item.id[2:]
        for item in result.spec.elements
        if isinstance(item, SegmentElement) and item.id.startswith("s_")
    }
    for name, start, end, ratio in result.problem_data.solid_feature_points:
        assert points[name].x == pytest.approx(
            (1 - ratio) * points[start].x + ratio * points[end].x
        )
        assert points[name].y == pytest.approx(
            (1 - ratio) * points[start].y + ratio * points[end].y
        )
    if test_id == "T11-C04-B10-L1":
        # The tetrahedron apex must not be coplanar in the oblique view.
        assert points["A"].y < min(points[name].y for name in "BCD")


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", ["T11-C07-B23-L3", "T11-C07-B24-L3"])
async def test_solid_height_uses_center_of_base(test_id: str):
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    points = {
        item.id: item for item in result.spec.elements if isinstance(item, PointElement)
    }
    assert points["p_S"].x == points["p_O"].x
    assert "s_SO" in {item.id for item in result.spec.elements}
    if test_id == "T11-C07-B24-L3":
        assert "s_OC" in {item.id for item in result.spec.elements}
