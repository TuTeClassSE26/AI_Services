"""The assigned sine graph is bounded by the stated interval."""

import math

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.extended_graph import (
    parse_extended_graph_evidence,
)
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)

STEM = r"""\textbf{Bài 2. Đồ thị hàm số lượng giác có tham số}
Cho hàm số
\[
f(x)=2\sin\left(2x-\frac{\pi}{3}\right)+1
\]
xét trên đoạn
\[
-\frac{\pi}{2}\le x\le\frac{3\pi}{2}.
\]
\begin{enumerate}
\item[a)] Xác định tập giá trị, chu kỳ và các điểm cực trị của hàm số trên đoạn đã cho.
\item[b)] Vẽ đồ thị $(C)$ của hàm số trên đoạn đã cho.
\item[c)] Tìm tất cả giá trị của tham số $m$ để phương trình
\[2\sin\left(2x-\frac{\pi}{3}\right)+1=m\]
có đúng $4$ nghiệm phân biệt trên đoạn đã cho.
\item[d)] Tìm tất cả giá trị của $m$ để đường thẳng $y=m$ cắt đồ thị $(C)$ tại đúng $3$ điểm phân biệt.
\item[e)] Gọi $A,B$ là hai điểm cực đại liên tiếp của đồ thị $(C)$.
\end{enumerate}"""


@pytest.mark.asyncio
async def test_parameterized_sine_graph_matches_interval_and_renders():
    evidence = parse_extended_graph_evidence(STEM)
    assert evidence.match_status.value == "SUPPORTED"
    assert evidence.domain_interval == (-math.pi / 2, 3 * math.pi / 2)
    snapshot = make_snapshot(STEM)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    elements = {element.id: element for element in result.spec.elements}
    assert "curve_graph_0" not in elements  # Drawing the graph is the student's task.
    assert {"curve_axis_x", "curve_axis_y", "lbl_formula"} <= elements.keys()
    assert "p_A" not in elements and "p_B" not in elements
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    assert b"background-color: #ffffff" in rendered.output_bytes
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports
