"""A cabin motion prompt needs a grounded wheel and bounded height graph."""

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

STEM = r"""\textbf{Bài 4. Lượng giác và chuyển động thực tế}
Một cabin của vòng quay quan sát chuyển động đều trên đường tròn tâm $O$, bán kính $20$ m.
Tâm vòng quay cách mặt đất $25$ m. Tại thời điểm $t=0$ (giây), cabin $A$
nằm ở vị trí thấp nhất. Vòng quay chuyển động ngược chiều kim đồng hồ với chu kỳ $40$ giây.
Gọi $h(t)$ là độ cao của cabin $A$ so với mặt đất tại thời điểm $t$.
\begin{enumerate}
\item[a)] Lập công thức biểu diễn $h(t)$ theo $t$.
\item[b)] Vẽ đồ thị hàm số $h(t)$ trong khoảng thời gian từ $0$ đến $80$ giây.
\item[c)] Tìm tất cả thời điểm trong $80$ giây đầu tiên mà cabin $A$ ở độ cao $35$ m.
\item[d)] Xác định khoảng thời gian liên tục dài nhất mà cabin $A$ ở độ cao không dưới $35$ m.
\item[e)] Một cabin $B$ nằm trên cùng vòng quay và luôn cách cabin $A$
một góc ở tâm bằng $120^\circ$ theo chiều chuyển động.
Tại $t=0$, cabin $B$ nằm trước cabin $A$ theo chiều quay.
\end{enumerate}"""


@pytest.mark.asyncio
async def test_ferris_wheel_motion_renders_ground_cabins_and_graph():
    evidence = parse_round_schematic_evidence(STEM)
    assert evidence.kind == "ferris_wheel_motion"
    assert evidence.wheel_data == (20.0, 25.0, 40.0, 80.0, 120.0)
    snapshot = make_snapshot(STEM)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    elements = {element.id: element for element in result.spec.elements}
    assert elements["p_A"].y > elements["p_O"].y
    assert elements["p_B"].y < elements["p_O"].y
    assert "curve_height_graph" not in elements
    assert "lbl_height_formula" not in elements
    assert {"curve_time_axis", "curve_height_axis"} <= elements.keys()
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports
