"""NativeSvgRenderer draws in pure Python and applies the SGK monochrome style."""

from unittest.mock import patch

from app.schemas.stem_visual import (
    PointElement,
    SegmentElement,
    ViewportLayout,
    VisualSpec,
)
from app.services.stem_visual.font_profile import FONT_FAMILY
from app.services.stem_visual.native_svg_renderer import NativeSvgRenderer
from app.services.stem_visual_stages import RenderResult


def _sample_spec() -> VisualSpec:
    return VisualSpec(
        layout=ViewportLayout(width=400.0, height=300.0),
        elements=(
            PointElement(id="pA", x=50.0, y=200.0, label="A", visible=True),
            PointElement(id="pB", x=250.0, y=200.0, label="B", visible=True),
            SegmentElement(id="sAB", from_point="pA", to_point="pB", style="solid"),
        ),
    )


def test_render_applies_sgk_style() -> None:
    result = NativeSvgRenderer().render(_sample_spec())
    assert result.is_successful is True
    assert result.renderer_engine == "native_svg"
    svg = result.output_bytes.decode("utf-8")
    assert 'stroke="black"' in svg
    assert 'stroke-width="1.5"' in svg
    assert f'font-family="{FONT_FAMILY}"' in svg
    assert 'font-size="18"' in svg
    assert "class=" not in svg


def test_render_failure_is_returned_unchanged() -> None:
    with patch(
        "app.services.stem_visual.native_svg_renderer.TrustedSvgRenderer.render",
        return_value=RenderResult(is_successful=False, detail_code="NATIVE_FAILED"),
    ):
        result = NativeSvgRenderer().render(_sample_spec())
    assert result.is_successful is False
    assert result.detail_code == "NATIVE_FAILED"
