"""Family identifiers cover the accepted high-school drawing domains."""

import re
from collections import Counter
from pathlib import Path

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.taxonomy import FAMILIES, VisualFamily, classify_visual

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


def test_taxonomy_has_ten_groups_and_sixty_four_case_budget():
    assert [definition.family for definition in FAMILIES] == list(VisualFamily)
    assert sum(definition.minimum_cases for definition in FAMILIES) == 64
    acceptance = (
        Path(__file__).resolve().parents[4]
        / "docs"
        / "STEM_VISUAL_MASTER_SPEC.md"
    ).read_text(encoding="utf-8")
    ids = re.findall(r"\| (G\d+-\d{2}) \|", acceptance)
    assert len(ids) == len(set(ids)) == 64
    counts = Counter(identity.split("-")[0] for identity in ids)
    assert counts == {
        definition.family.value: definition.minimum_cases for definition in FAMILIES
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "family,stem",
    (
        (VisualFamily.G1, "Cho hình thang ABCD. Vẽ hình minh họa."),
        (VisualFamily.G2, "Trong mặt phẳng Oxy cho A(0; 0), B(2; 1). Vẽ vectơ AB."),
        (VisualFamily.G3, "Trong Oxy cho A(1; 2), B(3; 4). Biểu diễn các điểm."),
        (VisualFamily.G4, "Trên đường tròn lượng giác, cho góc 30°. Biểu diễn điểm M."),
        (VisualFamily.G5, "Vẽ đồ thị y = tan(x)."),
        (VisualFamily.G6, "Vẽ đồ thị y = cot(x)."),
        (VisualFamily.G7, "Biểu diễn khoảng [-2;3) trên trục số."),
        (VisualFamily.G8, "Cho hình trụ có bán kính r=2 và chiều cao h=3. Vẽ hình."),
        (
            VisualFamily.G9,
            "Cho hình chóp S.ABCD có đáy ABCD là hình bình hành. Gọi M, N lần lượt là trung điểm của các cạnh SA và SB. Chứng minh MN song song với AB và mặt phẳng (ABCD).",
        ),
        (
            VisualFamily.G10,
            "Trong Oxyz cho A(1; 2; 3), B(2; 0; 1). Biểu diễn các điểm.",
        ),
    ),
)
async def test_supported_stem_has_expected_family(family, stem):
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(stem), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        family,
        result.reason,
        result.findings,
    )
    assert family in classify_visual(result.problem_data)
