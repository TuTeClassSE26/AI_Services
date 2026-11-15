"""Independent mathematical and layout oracles for catalog coordinate & vector cases.

Expected coordinates, dimensions, and vector relationships are derived
from docs/acceptance_catalog.md without using pipeline outputs as ground truth.
"""

from pathlib import Path

import pytest
from app.schemas.stem_visual import PointElement, VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from tools.acceptance_catalog_eval import _snapshot, load_cases

CASES = {
    "T10-C04-B11-L1": {
        "domain": "math.vector_coordinate",
        "points": {"O": (0.0, 0.0), "A": (3.0, 0.0), "B": (0.0, 4.0)},
        "vectors": {("O", "A"), ("O", "B")},
        "dot_product": 0.0,
    },
    "T10-C04-B11-L3": {
        "domain": "math.vector_coordinate",
        "has_vectors": True,
    },
    "T12-C02-B07-L1": {
        "domain": "math.coordinate_space",
        "points": {"M": (2.0, 3.0, 4.0)},
    },
    "T12-C02-B07-L3": {
        "domain": "math.coordinate_space",
        "points": {"A": (3.0, 0.0, 2.0), "B": (0.0, 4.0, 1.0)},
    },
    "T12-C02-B08-L1": {
        "domain": "math.coordinate_space",
        "points": {"A": (1.0, 2.0, 3.0), "B": (4.0, 6.0, 3.0)},
        "vectors": {("A", "B")},
    },
    "T10-C07-B19-L1": {
        "domain": "math.coordinate_plane",
    },
    "T10-C04-B08-L3": {
        "domain": "math.vector_coordinate",
    },
    "T10-C04-B09-L1": {
        "domain": "math.vector_coordinate",
        "points": {"A": (0.0, 0.0), "B": (6.0, 0.0), "M": (2.0, 0.0)},
        "vectors": {("A", "M"), ("A", "B")},
    },
    "T10-C04-B10-L1": {
        "domain": "math.vector_coordinate",
    },
    "T10-C04-B10-L3": {
        "domain": "math.vector_coordinate",
    },
}


def _case(test_id: str):
    cases = load_cases(Path("docs/acceptance_catalog.md"))
    return next(c for c in cases if c["test_id"] == test_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", list(CASES))
async def test_coordinate_catalog_oracles(test_id: str):
    expected = CASES[test_id]
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data is not None
    assert result.problem_data.domain == expected["domain"]

    if "points" in expected:
        actual_points = dict(result.problem_data.coordinate_points)
        for pt, coords in expected["points"].items():
            assert pt in actual_points, f"Point {pt} missing from {actual_points}"
            assert (
                actual_points[pt] == coords
            ), f"Point {pt} coords {actual_points[pt]} != {coords}"

    if "vectors" in expected:
        from app.schemas.stem_visual import SegmentObject

        actual_vectors = {
            obj.endpoints
            for obj in result.problem_data.objects
            if isinstance(obj, SegmentObject)
        }
        for v in expected["vectors"]:
            assert v in actual_vectors, f"Vector {v} not in {actual_vectors}"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("test_id", "required"),
    [
        ("T12-C02-B07-L1", {"p_projection_M_Oxy", "curve_projection_M_Oxy"}),
        ("T12-C02-B07-L3", {"p_projection_A_Ox", "p_projection_B_Oy"}),
        ("T12-C05-B14-L1", {"curve_plane_intercepts"}),
        ("T12-C05-B14-L3", {"curve_plane_z2", "curve_plane_xy4", "s_AB"}),
        ("T12-C05-B16-L3", {"curve_plane_z0", "curve_plane_y0"}),
    ],
)
async def test_coordinate_space_features(test_id: str, required: set[str]):
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data.domain == "math.coordinate_space"
    assert required <= {item.id for item in result.spec.elements}
    if test_id == "T12-C02-B07-L1":
        points = {
            item.id: item
            for item in result.spec.elements
            if isinstance(item, PointElement)
        }
        assert points["p_projection_M_Oxy"].x == points["p_M"].x
        assert points["p_projection_M_Oxy"].y > points["p_M"].y
