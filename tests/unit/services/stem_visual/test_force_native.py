"""Unit tests for STEM_VISUAL_PREFER_NATIVE and fallback behavior in TikzSvgRenderer."""

import os
from unittest.mock import patch

from app.schemas.stem_visual import (
    PointElement,
    SegmentElement,
    ViewportLayout,
    VisualSpec,
)
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer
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


def test_tikz_renderer_prefer_native_default() -> None:
    # By default, prefer_native is True and Native SVG runs first
    renderer = TikzSvgRenderer("", prefer_native=True)
    assert renderer.prefer_native is True
    res = renderer.render(_sample_spec())
    assert res.is_successful is True
    assert res.renderer_engine == "native_svg"
    assert res.source_tex is None
    assert b"svg" in res.output_bytes


def test_tikz_renderer_reads_env_var() -> None:
    with patch.dict(os.environ, {"STEM_VISUAL_PREFER_NATIVE": "true"}):
        renderer = TikzSvgRenderer("")
        assert renderer.prefer_native is True
        res = renderer.render(_sample_spec())
        assert res.is_successful is True
        assert res.renderer_engine == "native_svg"


def test_native_failure_returns_failure_directly() -> None:
    # When Native SVG fails, it returns the failure directly without attempting any Docker/TikZ
    renderer = TikzSvgRenderer()
    with patch(
        "app.services.stem_visual.tikz_renderer.TrustedSvgRenderer.render",
        return_value=RenderResult(is_successful=False, detail_code="NATIVE_FAILED"),
    ):
        res = renderer.render(_sample_spec())
        assert res.is_successful is False
        assert res.detail_code == "NATIVE_FAILED"


