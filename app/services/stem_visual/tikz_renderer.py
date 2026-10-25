"""Pure Native SVG renderer for STEM visual generation.

Uses TrustedSvgRenderer + SGK monochrome styling directly in Python.
Does not require Docker, TeX Live, or external compiler subprocesses.
"""

from __future__ import annotations

from dataclasses import replace
from xml.etree import ElementTree as ET

from app.schemas.stem_visual import VisualSpec
from app.services.stem_visual.font_profile import FONT_FAMILY, embedded_font_css
from app.services.stem_visual.native_svg import add_arrow_marker
from app.services.stem_visual.renderer import TrustedSvgRenderer
from app.services.stem_visual_stages import RenderResult


class TikzSvgRenderer:
    """Pure Native SVG renderer for production deployment without Docker/TeX dependencies."""

    def __init__(
        self,
        image: str = "",
        timeout: int = 45,
        prefer_native: bool | None = None,
        force_native: bool | None = None,
    ) -> None:
        self.image = image or "native-svg"
        self.timeout = timeout
        self.prefer_native = True
        self.force_native = True

    def render(self, spec: VisualSpec) -> RenderResult:
        """Render deterministic SVG using pure Python and SGK monochrome styling."""
        baseline = TrustedSvgRenderer().render(spec)
        if not baseline.is_successful:
            return baseline
        return self._render_sgk_svg(baseline, spec)

    def _render_native(self, spec: VisualSpec) -> RenderResult:
        """Alias for pure native render."""
        return self.render(spec)

    def _render_sgk_svg(
        self, baseline: RenderResult, spec: VisualSpec
    ) -> RenderResult:
        """Native SGK monochrome styling using embedded Latin Modern font."""
        root = ET.fromstring(baseline.output_bytes)
        root.set("style", "background-color: #ffffff")
        for node in list(root):
            tag = node.tag.rsplit("}", 1)[-1]
            if tag == "defs":
                root.remove(node)
                continue
            node.attrib.pop("class", None)
            if tag in ("line", "path", "polyline"):
                node.set("stroke", "black")
                node.set("stroke-width", "1.5")
                node.set("fill", "none")
            else:
                node.set("fill", "black")
            if tag == "text":
                node.set("font-family", FONT_FAMILY)
                node.set("font-size", "18")
        definitions = ET.Element("{http://www.w3.org/2000/svg}defs")
        style = ET.SubElement(
            definitions, "{http://www.w3.org/2000/svg}style", {"type": "text/css"}
        )
        style.text = embedded_font_css()
        if any(getattr(item, "arrow_end", False) for item in spec.elements):
            add_arrow_marker(definitions)
        root.insert(0, definitions)
        return replace(
            baseline,
            output_bytes=ET.tostring(root, encoding="utf-8"),
            source_tex=None,
            renderer_engine="native_svg",
        )

    # Backward compatibility alias
    _fallback_render = _render_sgk_svg


NativeSvgRenderer = TikzSvgRenderer
