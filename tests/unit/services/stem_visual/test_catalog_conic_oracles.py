"""Independent mathematical oracles for catalog conic cases."""

from pathlib import Path

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from tools.acceptance_catalog_eval import _snapshot, load_cases

CASES = {
    "T10-C07-B22-L1": {
        "domain": "math.conic",
        "conic_type": "ellipse",
    },
    "T10-C07-B22-L3": {
        "domain": "math.conic",
        "conic_type": "hyperbola",
    },
}


def _case(test_id: str):
    cases = load_cases(Path("docs/acceptance_catalog.md"))
    return next(c for c in cases if c["test_id"] == test_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("test_id", list(CASES))
async def test_conic_catalog_oracles(test_id: str):
    expected = CASES[test_id]
    case_data = _case(test_id)
    result = await StemVisualPipeline().run_pipeline(
        _snapshot(case_data["request"], 1), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data is not None
    assert result.problem_data.domain == expected["domain"]
    assert result.problem_data.conic_data is not None
    assert result.problem_data.conic_data[0] == expected["conic_type"]
