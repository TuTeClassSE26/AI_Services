"""Independent mathematical and geometric oracles for expanded catalog cases."""

from pathlib import Path

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.native_svg_renderer import NativeSvgRenderer
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from tools.acceptance_catalog_eval import _snapshot, load_cases

EXPANDED_CASES = {
    "T10-C04-B08-L1": "math.figure_ir",
    "T10-C04-B09-L3": "math.figure_ir",
    "T10-C05-B13-L3": "math.number_line",
    "T10-C05-B14-L3": "math.number_line",
    "T10-C06-B15-L3": "math.extended_graph",
    "T10-C06-B16-L3": "math.function_graph",
    "T10-C06-B18-L1": "math.extended_graph",
    "T10-C06-B18-L3": "math.extended_graph",
    "T10-C07-B19-L3": "math.line_circle",
    "T10-C07-B20-L1": "math.line_circle",
    "T10-C07-B20-L3": "math.line_circle",
    "T10-C07-B21-L3": "math.line_circle",
    "T10-C08-B23-L1": "math.schematic_geometry",
    "T10-C08-B23-L3": "math.schematic_geometry",
    "T10-C08-B24-L1": "math.schematic_geometry",
    "T10-C08-B24-L3": "math.schematic_geometry",
    "T10-C08-B25-L1": "math.schematic_geometry",
    "T10-C08-B25-L3": "math.schematic_geometry",
    "T10-C09-B26-L1": "math.schematic_geometry",
    "T10-C09-B26-L3": "math.schematic_geometry",
    "T11-C01-B03-L1": "math.extended_graph",
    "T11-C01-B03-L3": "math.extended_graph",
    "T11-C01-B04-L3": "math.extended_graph",
    "T11-C02-B05-L1": "math.number_line",
    "T11-C02-B05-L3": "math.schematic_geometry",
    "T11-C02-B06-L1": "math.schematic_geometry",
    "T11-C03-B08-L1": "math.schematic_geometry",
    "T11-C04-B10-L1": "math.figure_ir",
    "T11-C04-B10-L3": "math.figure_ir",
    "T11-C04-B11-L1": "math.figure_ir",
    "T11-C04-B11-L3": "math.figure_ir",
    "T11-C04-B12-L1": "math.figure_ir",
    "T11-C04-B12-L3": "math.figure_ir",
    "T11-C04-B13-L1": "math.figure_ir",
    "T11-C04-B13-L3": "math.figure_ir",
    "T11-C04-B14-L3": "math.schematic_geometry",
    "T11-C05-B16-L3": "math.extended_graph",
    "T11-C05-B17-L1": "math.piecewise_graph",
    "T11-C05-B17-L3": "math.piecewise_graph",
    "T11-C06-B18-L1": "math.figure_ir",
    "T11-C06-B18-L3": "math.extended_graph",
    "T11-C06-B19-L1": "math.extended_graph",
    "T11-C06-B19-L3": "math.extended_graph",
    "T11-C06-B20-L1": "math.extended_graph",
    "T11-C06-B20-L3": "math.extended_graph",
    "T11-C06-B21-L1": "math.extended_graph",
    "T11-C06-B21-L3": "math.extended_graph",
    "T11-C07-B22-L1": "math.figure_ir",
    "T11-C07-B22-L3": "math.figure_ir",
    "T11-C07-B23-L1": "math.figure_ir",
    "T11-C07-B23-L3": "math.figure_ir",
    "T11-C07-B25-L1": "math.schematic_geometry",
    "T11-C07-B25-L3": "math.figure_ir",
    "T11-C07-B26-L1": "math.figure_ir",
    "T11-C07-B27-L1": "math.figure_ir",
    "T11-C08-B30-L1": "math.schematic_geometry",
    "T11-C08-B30-L3": "math.schematic_geometry",
    "T11-C09-B31-L1": "math.extended_graph",
    "T11-C09-B31-L3": "math.extended_graph",
    "T11-C09-B32-L1": "math.extended_graph",
    "T11-C09-B32-L3": "math.extended_graph",
    "T11-C09-B33-L1": "math.extended_graph",
    "T11-C09-B33-L3": "math.extended_graph",
    "T12-C01-B01-L1": "math.extended_graph",
    "T12-C01-B01-L3": "math.extended_graph",
    "T12-C01-B02-L1": "math.extended_graph",
    "T12-C01-B02-L3": "math.extended_graph",
    "T12-C01-B03-L1": "math.extended_graph",
    "T12-C01-B03-L3": "math.extended_graph",
    "T12-C01-B04-L1": "math.extended_graph",
    "T12-C01-B04-L3": "math.extended_graph",
    "T12-C02-B06-L1": "math.figure_ir",
    "T12-C02-B06-L3": "math.figure_ir",
    "T12-C03-B09-L1": "math.number_line",
    "T12-C03-B09-L3": "math.number_line",
    "T12-C03-B10-L1": "math.number_line",
    "T12-C03-B10-L3": "math.number_line",
    "T12-C04-B11-L3": "math.extended_graph",
    "T12-C04-B12-L1": "math.extended_graph",
    "T12-C04-B12-L3": "math.extended_graph",
    "T12-C04-B13-L1": "math.extended_graph",
    "T12-C04-B13-L3": "math.extended_graph",
    "T12-C05-B14-L1": "math.figure_ir",
    "T12-C05-B14-L3": "math.figure_ir",
    "T12-C05-B15-L1": "math.figure_ir",
    "T12-C05-B15-L3": "math.figure_ir",
    "T12-C05-B16-L1": "math.figure_ir",
    "T12-C05-B16-L3": "math.figure_ir",
    "T12-C06-B18-L3": "math.schematic_geometry",
    "T12-C06-B19-L1": "math.schematic_geometry",
    "T12-C06-B19-L3": "math.schematic_geometry",
}


def _case(test_id: str):
    cases = load_cases(Path("docs/acceptance_catalog.md"))
    return next(c for c in cases if c["test_id"] == test_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", list(EXPANDED_CASES))
async def test_expanded_catalog_oracles(test_id: str):
    expected_domain = EXPANDED_CASES[test_id]
    case_data = _case(test_id)
    snapshot = _snapshot(case_data["request"], 1)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data is not None
    assert result.problem_data.domain == expected_domain
    assert result.spec is not None
    assert len(result.spec.elements) > 0

    # Verify SVG Gate reports G7-G9
    renderer = NativeSvgRenderer()
    render = renderer.render(result.spec)
    assert render.is_successful
    verifier = StrictTriangleSvgVerifier()
    reports = verifier.verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, render
    )
    assert len(reports) == 3
    assert all(r.passed for r in reports)


@pytest.mark.asyncio
async def test_a_figure_the_text_does_not_give_is_not_invented():
    # "Six points on a grid with two pairs of equal vectors": the points are the task,
    # so the wording templates draw nothing and the AI describer designs the figure.
    case_data = _case("T10-C04-B07-L3")
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status != VisualStatus.SPEC_GENERATED
