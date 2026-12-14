"""Independent mathematical oracles for catalog coordinate & vector cases.

Expected coordinates, vectors, planes and lines are derived from docs/acceptance_catalog.md
without using pipeline outputs as ground truth. Coordinate figures are read from the
wording into a figure description (figure_ir) and drawn by its renderer.
"""

import json
import math
from pathlib import Path

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.native_svg_renderer import NativeSvgRenderer
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from tools.acceptance_catalog_eval import _snapshot, load_cases

CASES = {
    "T10-C04-B11-L1": {
        "kind": "oxy",
        "points": {"O": (0.0, 0.0), "A": (3.0, 0.0), "B": (0.0, 4.0)},
        "vectors": {"OA", "OB"},
    },
    "T10-C04-B11-L3": {
        "kind": "oxy",
        # H is the foot of C on AB.
        "points": {"A": (0.0, 0.0), "B": (4.0, 0.0), "C": (1.0, 3.0), "H": (1.0, 0.0)},
        "vectors": {"AB", "AC"},
    },
    "T12-C02-B07-L1": {
        "kind": "oxyz",
        "points": {"M": (2.0, 3.0, 4.0), "M'": (2.0, 3.0, 0.0)},
    },
    "T12-C02-B07-L3": {
        "kind": "oxyz",
        "points": {"A": (3.0, 0.0, 2.0), "B": (0.0, 4.0, 1.0)},
    },
    "T12-C02-B08-L1": {
        "kind": "oxyz",
        "points": {"A": (1.0, 2.0, 3.0), "B": (4.0, 6.0, 3.0)},
        "vectors": {"AB"},
    },
    "T10-C07-B19-L1": {"kind": "oxy", "points": {"A": (1.0, 2.0), "B": (4.0, 5.0)}},
    "T10-C04-B08-L3": {
        "kind": "oxy",
        # The fourth vertex of the parallelogram: C = B + D - A.
        "points": {"A": (0.0, 0.0), "B": (4.0, 0.0), "C": (5.0, 3.0), "D": (1.0, 3.0)},
        "vectors": {"AB", "AD", "BD"},
    },
    "T10-C04-B09-L1": {
        "kind": "oxy",
        "points": {"A": (0.0, 0.0), "B": (6.0, 0.0), "M": (2.0, 0.0)},
        "vectors": {"AM", "AB"},
    },
    "T10-C04-B10-L1": {
        "kind": "oxy",
        "points": {"A": (-2.0, 1.0), "B": (3.0, 4.0)},
        "vectors": {"AB"},
    },
    "T10-C04-B10-L3": {"kind": "oxy", "vectors": {"AB", "AC"}},
    "T11-C06-B18-L1": {
        "kind": "oxy",
        "points": {f"P{n}": (float(n), float(2**n)) for n in range(5)},
    },
}


def _case(test_id: str):
    cases = load_cases(Path("docs/acceptance_catalog.md"))
    return next(c for c in cases if c["test_id"] == test_id)


async def _figure(test_id: str):
    snapshot = _snapshot(_case(test_id)["request"], 1)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert (
        result.problem_data is not None
        and result.problem_data.domain == "math.figure_ir"
    )
    rendered = NativeSvgRenderer().render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports
    ir = json.loads(result.problem_data.figure_ir)
    return ir["kind"], ir[ir["kind"]], result


def _coordinates(point: dict) -> tuple[float, ...]:
    return tuple(point[axis] for axis in ("x", "y", "z") if axis in point)


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", list(CASES))
async def test_coordinate_catalog_oracles(test_id: str):
    expected = CASES[test_id]
    kind, figure, _ = await _figure(test_id)
    assert kind == expected["kind"]
    points = {p["name"]: _coordinates(p) for p in figure["points"]}
    for name, value in expected.get("points", {}).items():
        assert name in points, f"Point {name} missing from {points}"
        assert all(
            math.isclose(a, b, abs_tol=1e-6)
            for a, b in zip(points[name], value, strict=True)
        ), name
    assert expected.get("vectors", set()) <= set(figure["vectors"])


@pytest.mark.asyncio
async def test_projections_are_joined_to_their_points():
    _, figure, result = await _figure("T12-C02-B07-L3")
    points = {p["name"]: _coordinates(p) for p in figure["points"]}
    # A onto Ox, Oy and Oxy, B likewise: every foot is computed, none is invented.
    feet = {value for name, value in points.items() if name not in ("A", "B")}
    assert {
        (3.0, 0.0, 0.0),
        (0.0, 0.0, 0.0),
        (3.0, 0.0, 0.0),
        (0.0, 4.0, 0.0),
    } <= feet | {(0.0, 0.0, 0.0)}
    assert (3.0, 0.0, 0.0) in feet and (0.0, 4.0, 0.0) in feet
    assert all(segment[0] in "AB" for segment in figure["segments"])
    ids = {element.id for element in result.spec.elements}
    assert {"p_A", "p_B"} <= ids


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("test_id", "planes"),
    [
        ("T12-C05-B14-L1", [(1.0, 1.0, 1.0, -6.0)]),
        ("T12-C05-B14-L3", [(0.0, 0.0, 1.0, -2.0), (1.0, 1.0, 0.0, -4.0)]),
        ("T12-C05-B16-L3", [(0.0, 0.0, 1.0, 0.0), (0.0, 1.0, 0.0, 0.0)]),
    ],
)
async def test_any_plane_equation_is_read(
    test_id: str, planes: list[tuple[float, ...]]
):
    kind, figure, _ = await _figure(test_id)
    assert kind == "oxyz"
    assert [(p["a"], p["b"], p["c"], p["d"]) for p in figure["planes"]] == planes


@pytest.mark.asyncio
async def test_the_line_where_two_planes_meet_is_drawn():
    _, figure, _ = await _figure("T12-C05-B14-L3")
    (line,) = figure["lines"]
    # The line lies in z = 2 and x + y = 4.
    for t in (0.0, 1.0):
        x, y, z = (
            line[k] + t * line[d] for k, d in (("x0", "u"), ("y0", "v"), ("z0", "w"))
        )
        assert math.isclose(z, 2.0) and math.isclose(x + y, 4.0)


@pytest.mark.asyncio
async def test_lines_and_their_marked_parameters_are_read():
    _, figure, _ = await _figure("T12-C05-B15-L1")
    (line,) = figure["lines"]
    assert (line["x0"], line["y0"], line["z0"], line["u"], line["v"], line["w"]) == (
        1,
        0,
        2,
        2,
        1,
        -1,
    )
    points = {p["name"]: _coordinates(p) for p in figure["points"]}
    assert points == {"M0": (1.0, 0.0, 2.0), "M1": (3.0, 1.0, 1.0)}
    _, both, _ = await _figure("T12-C05-B15-L3")
    assert [line["name"] for line in both["lines"]] == ["d1", "d2"]
