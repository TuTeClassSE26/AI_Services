"""Independent oracles for catalog Venn diagram cases."""

from pathlib import Path

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from tools.acceptance_catalog_eval import load_cases

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)

VENN_CASES = {
    "T11-C08-B28-L1": (("A", "B"), "A∩B"),
    "T11-C08-B28-L3": (("A", "B", "C"), "(A∪B)∩C"),
    "T11-C08-B29-L1": (("A", "B"), "A∪B"),
    "T11-C08-B29-L3": (("A", "B"), "(A-B)∪(B-A)"),
    "T12-C06-B18-L1": (("A", "B"), "A∩B"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id,expected", list(VENN_CASES.items()))
async def test_catalog_venn_diagram_oracles(test_id, expected):
    """Venn diagrams preserve sets and enforce non-leakage on question stems."""
    expected_sets, expected_region = expected
    cases = {c["test_id"]: c for c in load_cases(Path("docs/acceptance_catalog.md"))}
    stem = cases[test_id]["request"]

    # 1. Plain question snapshot: no answer leakage (no shading)
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(stem),
        policy=VisualPolicy.REQUIRED,
    )
    assert result.status == VisualStatus.SPEC_GENERATED, result.findings
    assert result.problem_data.visual_template == "venn_diagram_v1"
    assert result.problem_data.venn_data == (expected_sets, "")

    elements = {item.id: item for item in result.spec.elements}
    assert "venn_universe" in elements
    assert "venn_frame" in elements
    for name in expected_sets:
        assert f"venn_circle_{name}" in elements
        assert f"venn_label_{name}" in elements

    # Verify no answer leakage for regular question
    assert not any(el_id.startswith("venn_shade_") for el_id in elements)

    # 2. Figure data snapshot: region is rendered as given data
    draft = make_snapshot("Quan sát hình bên.")
    draft = draft.model_copy(update={"visual_role": "data", "figure_source": stem})
    data_snapshot = draft.model_copy(
        update={"snapshot_hash": compute_canonical_snapshot_hash(draft)}
    )
    data_result = await StemVisualPipeline().run_pipeline(
        data_snapshot,
        policy=VisualPolicy.REQUIRED,
    )
    assert data_result.status == VisualStatus.SPEC_GENERATED
    assert data_result.problem_data.venn_data == (expected_sets, expected_region)
    data_elements = {item.id: item for item in data_result.spec.elements}
    assert any(el_id.startswith("venn_shade_") for el_id in data_elements)
