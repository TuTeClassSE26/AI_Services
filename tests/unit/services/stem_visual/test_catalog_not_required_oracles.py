"""Independent verification for catalog cases where no figure is required under AUTO policy."""

from pathlib import Path

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from tools.acceptance_catalog_eval import _snapshot, load_cases

NOT_REQUIRED_CASES = [
    "T10-C01-B01-L1",
    "T10-C01-B01-L3",
    "T11-C03-B08-L3",
    "T11-C03-B09-L3",
]


def _case(test_id: str):
    cases = load_cases(Path("docs/acceptance_catalog.md"))
    return next(c for c in cases if c["test_id"] == test_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", NOT_REQUIRED_CASES)
async def test_not_required_cases_under_auto(test_id: str):
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.AUTO
    )
    assert result.status == VisualStatus.NOT_REQUIRED
    assert result.detail_code == "VISUAL_NOT_REQUIRED"
