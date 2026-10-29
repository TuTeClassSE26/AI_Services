"""Independent oracles for catalog lesson C02 (linear inequality regions).

Expected constraints and vertices are transcribed from docs/acceptance_catalog.md,
not read back from the pipeline. They prove input fidelity of the parsed region;
hatch/boundary layout still needs the separate layout oracle and teacher review.
"""

from itertools import combinations
from pathlib import Path

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from tools.acceptance_catalog_eval import load_cases

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)

# (a, b, c, op) means a*x + b*y op c.
CASES = {
    "T10-C02-B03-L1": {
        "constraints": {(2.0, 1.0, 4.0, "≤")},
        "inside": [(0.0, 0.0)],
        "outside": [(3.0, 3.0)],
        "boundary_in_region": True,
    },
    "T10-C02-B03-L3": {
        "constraints": {(-1.0, 2.0, 2.0, ">")},
        "inside": [(0.0, 2.0)],
        "outside": [(0.0, 0.0)],
        "boundary_in_region": False,
    },
    "T10-C02-B04-L1": {
        "constraints": {
            (1.0, 0.0, 0.0, "≥"),
            (0.0, 1.0, 0.0, "≥"),
            (1.0, 1.0, 4.0, "≤"),
        },
        "vertices": {(0.0, 0.0), (4.0, 0.0), (0.0, 4.0)},
    },
    "T10-C02-B04-L3": {
        "constraints": {
            (1.0, 0.0, 0.0, "≥"),
            (0.0, 1.0, 0.0, "≥"),
            (1.0, 1.0, 6.0, "≤"),
            (2.0, 1.0, 8.0, "≤"),
        },
        "vertices": {(0.0, 0.0), (4.0, 0.0), (2.0, 4.0), (0.0, 6.0)},
        "objective": ((3.0, 2.0), 14.0, (2.0, 4.0)),
    },
}


def _holds(constraint, point, tol=1e-9):
    a, b, c, op = constraint
    value = a * point[0] + b * point[1]
    return {
        "≤": value <= c + tol,
        "≥": value >= c - tol,
        "<": value < c - tol,
        ">": value > c + tol,
    }[op]


def _polygon_vertices(constraints):
    """Independent half-plane intersection by brute-force line pairs."""
    result = set()
    for (a1, b1, c1, _), (a2, b2, c2, _) in combinations(constraints, 2):
        det = a1 * b2 - a2 * b1
        if abs(det) < 1e-12:
            continue
        point = ((c1 * b2 - c2 * b1) / det, (a1 * c2 - a2 * c1) / det)
        if all(_holds(c, point) for c in constraints):
            result.add((round(point[0], 9) + 0.0, round(point[1], 9) + 0.0))
    return result


def _case(test_id):
    return next(
        case
        for case in load_cases(Path("docs/acceptance_catalog.md"))
        if case["test_id"] == test_id
    )


async def _run(test_id):
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(_case(test_id)["request"]), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, result.findings
    return result


def _parsed_constraints(problem_data):
    if problem_data.linear_region is not None:
        return {tuple(problem_data.linear_region)}
    return set(problem_data.linear_system)


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", list(CASES))
async def test_pipeline_keeps_exactly_the_stated_constraints(test_id):
    """No constraint may be dropped, added or altered."""
    result = await _run(test_id)
    assert _parsed_constraints(result.problem_data) == CASES[test_id]["constraints"]


@pytest.mark.parametrize("test_id", ["T10-C02-B03-L1", "T10-C02-B03-L3"])
def test_half_plane_test_points_match_catalog(test_id):
    """Catalog test points and boundary membership follow from the inequality."""
    spec = CASES[test_id]
    (constraint,) = spec["constraints"]
    assert all(_holds(constraint, p) for p in spec["inside"])
    assert not any(_holds(constraint, p) for p in spec["outside"])
    a, b, c, _ = constraint
    on_boundary = (c / a, 0.0) if a else (0.0, c / b)
    assert _holds(constraint, on_boundary) is spec["boundary_in_region"]


@pytest.mark.parametrize("test_id", ["T10-C02-B04-L1", "T10-C02-B04-L3"])
def test_catalog_vertices_are_the_region_vertices(test_id):
    assert (
        _polygon_vertices(CASES[test_id]["constraints"]) == CASES[test_id]["vertices"]
    )


def test_catalog_objective_maximum_matches_vertices():
    (cx, cy), maximum, argmax = CASES["T10-C02-B04-L3"]["objective"]
    values = {v: cx * v[0] + cy * v[1] for v in CASES["T10-C02-B04-L3"]["vertices"]}
    assert max(values.values()) == maximum
    assert values[argmax] == maximum


@pytest.mark.asyncio
async def test_objective_answer_is_not_drawn_on_the_student_figure():
    """B04-L3 forbids writing the optimum or the optimal vertex on the figure."""
    result = await _run("T10-C02-B04-L3")
    labels = " ".join(
        str(getattr(element, "label", "") or "") for element in result.spec.elements
    )
    assert "14" not in labels.split()
    assert "(2;4)" not in labels.replace(" ", "")
    assert "(2,4)" not in labels.replace(" ", "")
