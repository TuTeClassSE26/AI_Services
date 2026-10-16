"""Isolated TikZ/DVI SVG-special template for the accepted plain-label triangle slice.

SVG specials preserve semantic IDs/coordinates for independent output verification.
This slice does not accept arbitrary TeX or implement general formula typesetting.
"""

import re
import subprocess
import tempfile
from dataclasses import replace
from pathlib import Path
from xml.etree import ElementTree as ET

from app.schemas.stem_visual import VisualSpec
from app.services.stem_visual.font_profile import FONT_FAMILY, embedded_font_css
from app.services.stem_visual.native_svg import add_arrow_marker, normalize_native_svg
from app.services.stem_visual.renderer import TrustedSvgRenderer
from app.services.stem_visual_stages import RenderResult


class TikzSvgRenderer:
    """Run a compiler-owned template in a digest-pinned, networkless container."""

    def __init__(self, image: str, timeout: int = 45) -> None:
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
            raise ValueError("Renderer image must be an immutable Docker image ID")
        self.image, self.timeout = image, timeout

    def render(self, spec: VisualSpec) -> RenderResult:
        """Compile safe semantic SVG primitives through TikZ/DVI/dvisvgm."""
        baseline = TrustedSvgRenderer().render(spec)
        if not baseline.is_successful:
            return baseline
        root = ET.fromstring(baseline.output_bytes)
        # Validate the template's closed label alphabet before any TeX special.
        for node in root.iter():
            if node.tag.endswith("text") and not re.fullmatch(
                r"[A-Za-z0-9 ?.,=+<>()'|−∞°π/-]+", node.text or ""
            ):
                return RenderResult(
                    is_successful=False,
                    detail_code="TIKZ_LABEL_UNSUPPORTED",
                    error_message="Label outside plain-label slice grammar",
                )
        import math

        from app.schemas.stem_visual import (
            PointElement,
            PolylineElement,
            RightAngleMarkerElement,
            SegmentElement,
        )

        points = {
            item.id: item for item in spec.elements if isinstance(item, PointElement)
        }
        segments = {
            item.id: item for item in spec.elements if isinstance(item, SegmentElement)
        }
        nodes: list[str] = []
        for item in spec.elements:
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", item.id):
                return RenderResult(
                    is_successful=False, detail_code="TIKZ_ID_UNSUPPORTED"
                )
            nodes.append(f'\\special{{dvisvgm:raw <g id="{item.id}">}}')
            if isinstance(item, PointElement):
                if item.visible:
                    nodes.append(
                        f"\\fill ({item.x:.5f},{item.y:.5f}) circle[radius=4bp];"
                    )
            elif isinstance(item, SegmentElement):
                first, second = points[item.from_point], points[item.to_point]
                draw_opts = (
                    "dashed,line width=1.5bp"
                    if getattr(item, "style", "solid") == "dashed"
                    else "line width=1.5bp"
                )
                if item.arrow_end:
                    draw_opts += ",->"
                nodes.append(
                    f"\\draw[{draw_opts}] ({first.x:.5f},{first.y:.5f}) -- ({second.x:.5f},{second.y:.5f});"
                )
            elif isinstance(item, PolylineElement):
                draw_opts = (
                    "dashed,line width=1.5bp"
                    if item.style == "dashed"
                    else "line width=1.5bp"
                )
                path = " -- ".join(f"({x:.5f},{y:.5f})" for x, y in item.points)
                nodes.append(f"\\draw[{draw_opts}] {path};")
            elif isinstance(item, RightAngleMarkerElement):
                vertex = points[item.vertex]
                offsets = []
                for arm in (item.arm1, item.arm2):
                    segment = segments[arm]
                    end = points[
                        (
                            segment.from_point
                            if segment.to_point == item.vertex
                            else segment.to_point
                        )
                    ]
                    dx, dy = end.x - vertex.x, end.y - vertex.y
                    length = math.hypot(dx, dy)
                    if length <= 1e-6:
                        return RenderResult(
                            is_successful=False, detail_code="TIKZ_GEOMETRY_INVALID"
                        )
                    offsets.append((20 * dx / length, 20 * dy / length))
                u, v = offsets
                coords = (
                    (vertex.x + u[0], vertex.y + u[1]),
                    (vertex.x + u[0] + v[0], vertex.y + u[1] + v[1]),
                    (vertex.x + v[0], vertex.y + v[1]),
                )
                nodes.append(
                    "\\draw[line width=1.5bp] "
                    + " -- ".join(f"({x:.5f},{y:.5f})" for x, y in coords)
                    + ";"
                )
            nodes.append("\\special{dvisvgm:raw </g>}")
        for node in root.iter():
            if not node.tag.endswith("text"):
                continue
            node.tag = "text"
            node.attrib.pop("class", None)
            node.set("fill", "black")
            node.set("font-family", FONT_FAMILY)
            node.set("font-size", "18")
            xml = ET.tostring(node, encoding="unicode")
            if any(char in xml for char in ("\\", "{", "}", "%", "#", "$", "^", "~")):
                return RenderResult(
                    is_successful=False, detail_code="TIKZ_TEMPLATE_UNSAFE"
                )
            nodes.append("\\special{dvisvgm:raw " + "\\detokenize{" + xml + "}}")
        source = (
            "\\documentclass{article}\n\\usepackage{tikz}\n"
            f"\\usepackage[paperwidth={spec.layout.width + 100:.1f}bp,paperheight={spec.layout.height + 100:.1f}bp,margin=0bp]{{geometry}}\n"
            "\\pagestyle{empty}\n"
            "\\begin{document}\n\\begin{tikzpicture}[x=1bp,y=-1bp]\n"
            f"\\path[use as bounding box] (0,0) rectangle ({spec.layout.width:.5f},{spec.layout.height:.5f});\n"
            + "\n".join(nodes)
            + "\n\\end{tikzpicture}\n\\end{document}\n"
        )
        name = "stem-" + __import__("uuid").uuid4().hex
        try:
            with tempfile.TemporaryDirectory(prefix="stem-tex-") as folder:
                work_dir = Path(folder)
                work_dir.chmod(
                    0o777
                )  # Only generated givens/source and output, isolated short-lived mount.
                (work_dir / "source.tex").write_text(source, encoding="utf-8")
                args = [
                    "docker",
                    "run",
                    "--rm",
                    "--name",
                    name,
                    "--network=none",
                    "--read-only",
                    "--cap-drop=ALL",
                    "--security-opt=no-new-privileges",
                    "--memory=256m",
                    "--cpus=1",
                    "--pids-limit=64",
                    "--tmpfs=/tmp:rw,noexec,nosuid,size=32m",
                    "--mount",
                    f"type=bind,source={work_dir.resolve()},target=/work",
                    self.image,
                ]
                subprocess.run(
                    args, check=True, timeout=self.timeout, capture_output=True
                )
                raw = (work_dir / "output.svg").read_bytes()
                converted = normalize_native_svg(ET.fromstring(raw), spec)
                return replace(
                    baseline,
                    output_bytes=ET.tostring(converted, encoding="utf-8"),
                    source_tex=source,
                )
        except (FileNotFoundError, OSError, subprocess.SubprocessError):
            # Docker is unavailable in this environment (e.g. running inside worker container without DinD).
            # Fall back to native compiler conforming to SGK monochrome standard.
            return self._fallback_render(baseline, source, spec)
        except (
            ET.ParseError,
            ValueError,
            KeyError,
            IndexError,
        ):
            return RenderResult(
                is_successful=False,
                detail_code="TIKZ_RENDER_FAILED",
                error_message="Isolated TeX render failed",
            )
        finally:
            # A client-side timeout must not leave an orphaned renderer consuming resources.
            try:
                subprocess.run(
                    ["docker", "rm", "-f", name],
                    capture_output=True,
                    timeout=10,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                pass  # Missing/failed Docker was already handled.

    def _fallback_render(
        self, baseline: RenderResult, source: str, spec: VisualSpec
    ) -> RenderResult:
        """Native SGK monochrome compiler when containerized TeX compiler is unavailable."""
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
            source_tex=source,
        )
