"""The two solutions of the assigned trig equation form a horizontal chord."""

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

STEM = r"""\textbf{Bài 5. Phương trình lượng giác và dây cung}
Cho phương trình
\[
2\cos^2x-3\sin x+1=0.
\]
\begin{enumerate}
\item[a)] Giải phương trình trên nửa khoảng $[0;2\pi)$.
\item[b)] Biểu diễn các nghiệm tìm được trên đường tròn lượng giác.
\item[c)] Gọi $M,N$ là hai điểm biểu diễn các nghiệm phân biệt.
Tính độ dài dây cung $MN$.
\item[d)] Tính diện tích tam giác $OMN$.
\item[e)] Gọi $H$ là trung điểm của $MN$. Xác định tọa độ $H$
và viết phương trình đường thẳng $MN$.
\end{enumerate}"""


@pytest.mark.asyncio
async def test_trig_equation_chord_keeps_asked_roots_hidden():
    evidence = parse_round_schematic_evidence(STEM)
    assert evidence.kind == "unit_circle_equation_chord"
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(STEM), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    elements = {element.id: element for element in result.spec.elements}
    assert {
        "curve_circle",
        "curve_axis_x",
        "curve_axis_y",
        "lbl_given_equation",
    } <= elements.keys()
    assert {"p_M", "p_N", "p_H", "curve_MN"}.isdisjoint(elements)
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        make_snapshot(STEM),
        result.problem_data,
        result.requirement,
        result.spec,
        rendered,
    )
    assert all(report.passed for report in reports), reports
