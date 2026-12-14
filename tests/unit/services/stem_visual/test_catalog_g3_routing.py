"""Catalog regressions for typed G2/G3 routing and unit provenance."""

import json
import math
from pathlib import Path

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from tools.acceptance_catalog_eval import _snapshot, load_cases


def _catalog_snapshot(test_id: str):
    cases = load_cases(Path("docs/acceptance_catalog.md"))
    stem = next(case["request"] for case in cases if case["test_id"] == test_id)
    return _snapshot(stem, 1)


@pytest.mark.asyncio
async def test_general_triangle_without_right_angle_is_unsupported():
    """A centroid construction is outside the right-triangle grammar."""
    from app.services.stem_visual.templates.right_triangle import (
        TemplateMatchStatus,
        parse_right_triangle_evidence,
    )

    snap = _catalog_snapshot("T10-C04-B09-L3")
    ev = parse_right_triangle_evidence(snap.visual_source)
    assert ev.match_status == TemplateMatchStatus.UNSUPPORTED


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", ["T11-C07-B26-L3", "T11-C07-B27-L3"])
async def test_unitless_solid_lengths_do_not_gain_centimeters(test_id):
    """Unitless source quantities stay unitless through G3 and G5."""
    result = await StemVisualPipeline().run_pipeline(
        _catalog_snapshot(test_id),
        policy=VisualPolicy.REQUIRED,
    )
    assert result.status == VisualStatus.SPEC_GENERATED, result.findings
    assert all(
        constraint.unit == ""
        for constraint in result.problem_data.constraints
        if constraint.type == "length"
    )
    assert all(
        "cm" not in (getattr(element, "label", None) or "")
        for element in result.spec.elements
    )


@pytest.mark.asyncio
async def test_box_diagonal_and_primed_height_are_preserved():
    """The box fixture requires both the given AA-prime height and unknown AC."""
    result = await StemVisualPipeline().run_pipeline(
        _catalog_snapshot("T11-C07-B26-L3"),
        policy=VisualPolicy.REQUIRED,
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    solid = json.loads(result.problem_data.figure_ir)["solid"]
    assert {item["edge"]: item["value"] for item in solid["lengths"]} == {
        "AB": 3.0,
        "BC": 4.0,
        "AA'": 5.0,
    }
    assert solid["unit"] == "" and "AC" in solid["segments"]
    elements = {element.id: element for element in result.spec.elements}
    labels = {
        element.text.strip()
        for element in result.spec.elements
        if element.id.startswith("lbl_dim")
    }
    assert labels == {"3", "4", "5"}
    assert "curve_seg_AC" in elements
    assert elements["p_A"].x == pytest.approx(elements["p_Ap"].x, abs=0.02)


@pytest.mark.asyncio
async def test_unbraced_latex_angle_keeps_sas_and_unknown_side():
    """The L1 cosine-law figure contains the given 60-degree angle and no BC value."""
    result = await StemVisualPipeline().run_pipeline(
        _catalog_snapshot("T10-C03-B06-L1"),
        policy=VisualPolicy.REQUIRED,
    )
    assert result.status == VisualStatus.SPEC_GENERATED, result.findings
    elements = {element.id: element for element in result.spec.elements}
    assert elements["s_AB"].label == "6"
    assert elements["s_AC"].label == "8"
    assert elements["s_BC"].label == "?"
    a, b, c = (elements[f"p_{name}"] for name in "ABC")
    u, v = (b.x - a.x, b.y - a.y), (c.x - a.x, c.y - a.y)
    cosine = (u[0] * v[0] + u[1] * v[1]) / (math.hypot(*u) * math.hypot(*v))
    assert math.degrees(math.acos(cosine)) == pytest.approx(60, abs=0.1)
