"""A complete unit-circle construction retains its signed turns and coincident points."""

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.round_schematic import (
    parse_round_schematic_evidence,
)
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)

STEM = (
    r"Trong mặt phẳng tọa độ Oxy, cho đường tròn lượng giác (C) có tâm O(0; 0), bán kính R = 1. "
    r"Gọi A(1; 0), B(0; 1), C(−1; 0), D(0; −1). "
    r"Xét các góc lượng giác: \alpha=\frac{5\pi}{6}, \beta=-\frac{7\pi}{6}, "
    r"\gamma=\frac{17\pi}{6}, \delta=\frac{4\pi}{3}. "
    r"Gọi M, N, P, Q lần lượt là các điểm cuối. "
    r"Biểu diễn bốn góc, dựng bán kính và hình chiếu trên Ox, Oy; "
    r"kẻ tiếp tuyến tại A, B và các dây cung MQ, MP, PQ."
)

FULL_STEM = r"""Trong mặt phẳng tọa độ Oxy, cho đường tròn lượng giác (C) có tâm O(0; 0), bán kính R = 1, chiều dương ngược chiều kim đồng hồ. Gọi A(1; 0), B(0; 1), C(−1; 0), D(0; −1).

Xét các góc lượng giác:

\[ \alpha=\frac{5\pi}{6},\quad \beta=-\frac{7\pi}{6},\quad \gamma=\frac{17\pi}{6},\quad \delta=\frac{4\pi}{3}. \]

Gọi M, N, P, Q lần lượt là các điểm cuối của các góc α, β, γ, δ trên đường tròn (C).

Yêu cầu:

a) Biểu diễn bốn góc lượng giác trên cùng đường tròn, thể hiện đúng chiều quay và vị trí điểm cuối. Đánh dấu các điểm trùng nhau nếu có.

b) Dựng các bán kính OM, ON, OP, OQ. Gọi H₁, H₂, H₃, H₄ lần lượt là hình chiếu vuông góc của M, N, P, Q trên trục Ox; K₁, K₂, K₃, K₄ là các hình chiếu tương ứng trên trục Oy.

c) Ghi tọa độ chính xác của các điểm M, N, P, Q và các hình chiếu. Phân biệt các đoạn hình chiếu bằng nét đứt.

d) Kẻ tiếp tuyến d₁ của (C) tại A và tiếp tuyến d₂ tại B. Gọi T là giao điểm của d₁ với đường thẳng OM; S là giao điểm của d₂ với đường thẳng OQ. Biểu diễn các điểm T, S và đánh dấu góc vuông tại các tiếp điểm.

e) Vẽ các dây cung MQ, MP, PQ. Đánh dấu các góc ở tâm ∠MOQ và ∠MOP theo góc hình học nhỏ hơn hoặc bằng π.

f) Dựng hai đường thẳng:

\[ y=\frac12,\qquad y=-\frac{\sqrt3}{2}. \]

Xác định và đánh dấu tất cả giao điểm của mỗi đường thẳng với (C).

g) Ghi rõ những điểm trùng nhau, các giao điểm nằm trên trục tọa độ và các đoạn thẳng có cùng hình chiếu."""


@pytest.mark.asyncio
async def test_complete_unit_circle_construction():
    evidence = parse_round_schematic_evidence(STEM)
    assert evidence.kind == "unit_circle_construction"
    assert evidence.angle_degrees == (150.0, -210.0, 510.0, 240.0)
    snapshot = make_snapshot(STEM)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    elements = {element.id: element for element in result.spec.elements}
    assert elements["p_M"].x == pytest.approx(elements["p_Q"].x - 54.9, abs=0.05)
    assert elements["p_T"].x == 550
    assert elements["p_S"].y == 150
    assert elements["curve_projection_H123"].style == "dashed"
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


@pytest.mark.asyncio
@pytest.mark.parametrize("stem", (FULL_STEM, FULL_STEM.replace("\\", "\\\\")))
async def test_full_user_stem_is_supported(stem):
    evidence = parse_round_schematic_evidence(stem)
    assert evidence.kind == "unit_circle_construction", evidence
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
