"""Native SVG renderer for STEM visuals in the SGK (textbook) style.

Draws with TrustedSvgRenderer in pure Python, then applies the SGK monochrome
style: black strokes, white background and the embedded Latin Modern font.
No LaTeX compiler, Docker image or subprocess is involved.
"""

from __future__ import annotations

from dataclasses import replace
from xml.etree import ElementTree as ET

from app.schemas.stem_visual import VisualSpec
from app.services.stem_visual.font_profile import FONT_FAMILY, embedded_font_css
from app.services.stem_visual.native_svg import add_arrow_marker
from app.services.stem_visual.renderer import TrustedSvgRenderer
from app.services.stem_visual_stages import RenderResult


class NativeSvgRenderer:
    """Production renderer: deterministic SVG with SGK monochrome styling."""

    def render(self, spec: VisualSpec) -> RenderResult:
        """Render the spec to SVG and restyle it in the SGK format."""
        baseline = TrustedSvgRenderer().render(spec)
        if not baseline.is_successful:
            return baseline
        return self._apply_sgk_style(baseline, spec)

    def _apply_sgk_style(
        self, baseline: RenderResult, spec: VisualSpec
    ) -> RenderResult:
        """Black 1.5 strokes, 18px Latin Modern labels, white background."""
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
            renderer_engine="native_svg",
        )
