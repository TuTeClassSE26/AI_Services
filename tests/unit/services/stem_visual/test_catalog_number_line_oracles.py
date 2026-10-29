"""Independent semantic oracles for the catalog's first interval lesson."""

from pathlib import Path

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from tools.acceptance_catalog_eval import load_cases

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "test_id,values,closed,rows",
    [
        ("T10-C01-B02-L1", (-2.0, 3.0, 1.0, 5.0), (True, False, False, True), 2),
        (
            "T10-C01-B02-L3",
            (float("-inf"), 2.0, -1.0, 5.0, 3.0, float("inf")),
            (False, True, False, False, True, False),
            3,
        ),
    ],
)
async def test_given_intervals_match_independent_catalog_oracle(
    test_id, values, closed, rows
):
    """The student figure shows exactly the input sets and their endpoint semantics."""
    case = next(
        case
        for case in load_cases(Path("docs/acceptance_catalog.md"))
        if case["test_id"] == test_id
    )
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(case["request"]),
        policy=VisualPolicy.REQUIRED,
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data.number_line_data == ("intervals", values, closed)
    assert result.problem_data.number_line_result == ()
    elements = {item.id: item for item in result.spec.elements}
    assert all(f"curve_interval_{index}" in elements for index in range(rows))
    assert f"curve_interval_{rows}" not in elements
    for index, (left, right) in enumerate(zip(closed[::2], closed[1::2], strict=True)):
        assert (f"p_interval_{2 * index}" in elements) == left
        assert (f"p_interval_{2 * index + 1}" in elements) == right


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "test_id",
    [
        "T11-C03-B09-L1",
        "T11-C05-B15-L1",
        "T10-C05-B12-L1",
        "T10-C05-B12-L3",
        "T10-C05-B13-L1",
        "T10-C05-B14-L1",
        "T10-C06-B17-L3",
    ],
)
async def test_other_number_line_catalog_cases(test_id):
    case = next(
        case
        for case in load_cases(Path("docs/acceptance_catalog.md"))
        if case["test_id"] == test_id
    )
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(case["request"]),
        policy=VisualPolicy.REQUIRED,
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data is not None
    assert result.problem_data.domain == "math.number_line"
    assert len(result.spec.elements) > 0


@pytest.mark.asyncio
async def test_boxplot_uses_median_of_each_half() -> None:
    case = next(
        item
        for item in load_cases(Path("docs/acceptance_catalog.md"))
        if item["test_id"] == "T10-C05-B14-L3"
    )
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(case["request"]), policy=VisualPolicy.REQUIRED
    )

    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data.number_line_data == (
        "boxplot",
        (1.0, 2.0, 3.5, 6.0, 8.0),
        (),
    )
    assert any(item.id == "box_quartiles" for item in result.spec.elements)
