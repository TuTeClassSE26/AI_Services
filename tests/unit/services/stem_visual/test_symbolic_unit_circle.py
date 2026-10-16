"""A symbolic unit-circle problem must not be rendered as a rectangle."""

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.round_schematic import (
    parse_round_schematic_evidence,
)
from app.services.stem_visual.templates.schematic import parse_schematic_evidence
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)

STEM = r"""Trong mặt phẳng tọa độ Oxy, cho đường tròn lượng giác (C) tâm O, bán kính bằng 1. Gọi A(1; 0) và B(0; 1).
Với mỗi góc α thỏa mãn \(0<\alpha<\dfrac{\pi}{2}\), lấy điểm M thuộc cung nhỏ AB sao cho góc lượng giác (OA, OM) bằng α.
Tiếp tuyến tại A của đường tròn (C) cắt tia OM tại P. Tiếp tuyến tại B cắt tia OM tại Q nếu có giao điểm.
a) Xác định tọa độ của M, P theo α. Giải thích vì sao tia OM không cắt tiếp tuyến tại B khi \(0<\alpha<\dfrac{\pi}{2}\).
b) Gọi H, K lần lượt là hình chiếu vuông góc của M trên Ox và Oy. Chứng minh rằng diện tích hình chữ nhật OHMK bằng \(\dfrac12\sin 2\alpha\).
c) Tính diện tích tam giác OAP theo α. Tìm giá trị của α để diện tích tam giác OAP bằng 1.
d) Đường thẳng đi qua M và vuông góc với OM cắt Ox, Oy lần lượt tại E và F. Chứng minh rằng:
\[ \frac{1}{OE^2}+\frac{1}{OF^2}=1. \]
e) Tìm α để diện tích tam giác OEF nhỏ nhất.
Hình minh họa cần thiết: Đường tròn lượng giác, tiếp tuyến, hình chiếu và đường thẳng EF."""

PERSISTED_STYLE_STEM = r"""Trong mặt phẳng tọa độ $Oxy$, cho đường tròn lượng giác
$(C)$ tâm $O$, bán kính bằng $1$. Gọi $A(1;0)$ và $B(0;1)$.
Với mỗi góc $\alpha$ thỏa mãn $0<\alpha<\dfrac{\pi}{2}$,
lấy điểm $M$ thuộc cung nhỏ $AB$. Tiếp tuyến tại $A$ cắt tia $OM$ tại $P$.
Gọi $H,K$ lần lượt là hình chiếu vuông góc của $M$ trên $Ox$ và $Oy$.
Chứng minh diện tích hình chữ nhật $OHMK$. Đường thẳng qua $M$ và vuông góc với $OM$
cắt $Ox,Oy$ lần lượt tại $E,F$. Tìm diện tích tam giác $OEF$ nhỏ nhất."""


@pytest.mark.asyncio
async def test_symbolic_unit_circle_rendered_with_tangents_and_projections():
    assert parse_schematic_evidence(STEM).match_status.value == "UNSUPPORTED"
    assert parse_round_schematic_evidence(STEM).kind == "unit_circle_variable"
    snapshot = make_snapshot(STEM)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    elements = {element.id: element for element in result.spec.elements}
    assert elements["p_Q"].x > elements["p_A"].x
    assert elements["p_Q"].y == elements["p_B"].y
    assert elements["curve_projection_MH"].style == "dashed"
    assert "curve_EF" in elements
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


@pytest.mark.asyncio
async def test_persisted_latex_style_does_not_invent_q():
    assert (
        parse_round_schematic_evidence(PERSISTED_STYLE_STEM).kind
        == "unit_circle_variable_no_q"
    )
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(PERSISTED_STYLE_STEM), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    ids = {element.id for element in result.spec.elements}
    assert "p_Q" not in ids
    assert "curve_tangent_B" not in ids
    assert {"p_M", "p_P", "p_E", "p_F", "curve_EF"} <= ids
