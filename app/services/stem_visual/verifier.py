"""Downstream Visual Output Verifiers for G7, G8, G9.

- G7: Output Layout / Structure Verification (checks element manifest & clipping).
- G8: Semantic Fact Consistency (cross-checks rendered facts with ProblemData and Question Snapshot).
- G9: Answer Leakage Prevention (scans rendered text, attributes and metadata to prevent leaking final answer).
"""

from __future__ import annotations

import re
import unicodedata
from xml.etree import ElementTree

from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    LengthConstraint,
    ProblemData,
    RightAngleConstraint,
    SegmentElement,
    VisualRequirement,
    VisualSpec,
)
from app.services.stem_visual_stages import (
    RenderResult,
    VerificationStageResult,
    VisualVerifierProtocol,
)


class DefaultVisualVerifier(VisualVerifierProtocol):
    """Integrated verifier executing G7, G8, and G9 checks on rendered SVG output."""

    def verify_output(
        self,
        snapshot: FinalQuestionSnapshot,
        problem_data: ProblemData,
        requirement: VisualRequirement,
        spec: VisualSpec,
        render_result: RenderResult,
    ) -> tuple[VerificationStageResult, ...]:
        """Perform G7, G8, and G9 verification passes."""
        reports: list[VerificationStageResult] = []

        # --- G7: Output Structure / Layout Verification ---
        g7_findings: list[str] = []
        if not render_result.is_successful or not render_result.output_bytes:
            g7_findings.append("Render output is empty or rendering failed")

        root: ElementTree.Element | None = None
        if render_result.output_bytes:
            try:
                root = ElementTree.fromstring(render_result.output_bytes)
                if not root.tag.endswith("svg"):
                    g7_findings.append(
                        "Rendered output root tag is not an <svg> element"
                    )
            except Exception as ex:
                g7_findings.append(f"Rendered output is not valid XML/SVG: {ex}")

        # Viewport dimensions check
        vp_width = float(render_result.width) if render_result.width > 0 else 600.0
        vp_height = float(render_result.height) if render_result.height > 0 else 450.0

        if root is not None:
            # Map of rendered SVG elements by id and tag
            svg_nodes_by_id: dict[str, ElementTree.Element] = {}
            rendered_tags: list[str] = []
            text_nodes: list[ElementTree.Element] = []

            for elem in root.iter():
                clean_tag = elem.tag.split("}")[-1]
                rendered_tags.append(clean_tag)
                elem_id = elem.attrib.get("id")
                if elem_id:
                    svg_nodes_by_id[elem_id] = elem
                if clean_tag == "text":
                    text_nodes.append(elem)

            # Ensure the SVG actually contains graphical shapes
            geometric_shape_tags = {
                "line",
                "path",
                "circle",
                "polygon",
                "polyline",
                "rect",
            }
            if not any(t in geometric_shape_tags for t in rendered_tags):
                g7_findings.append(
                    "G7 Structural failure: rendered SVG contains no geometric shapes"
                )

            # Check that required elements actually exist in the SVG DOM (not just the manifest)
            for req_el in requirement.required_elements:
                t_id = req_el.element_id
                candidates = {
                    t_id,
                    f"p_{t_id}",
                    f"s_{t_id}",
                    f"ram_{t_id}",
                    f"lbl_{t_id}",
                    f"lbl_p_{t_id}",
                    f"lbl_s_{t_id}",
                }
                for spec_element in spec.elements:
                    elem_bindings = getattr(spec_element, "bindings", ())
                    if t_id in elem_bindings or t_id == spec_element.id:
                        candidates.add(spec_element.id)
                        candidates.add(f"lbl_{spec_element.id}")

                if not any(c in svg_nodes_by_id for c in candidates):
                    g7_findings.append(
                        f"G7 Structural failure: required element '{t_id}' (type '{req_el.element_type}') missing in SVG DOM"
                    )

            # Ensure that required text labels exist if spec has labels
            spec_labels_count = sum(
                1 for e in spec.elements if getattr(e, "label", None)
            )
            if spec_labels_count > 0 and len(text_nodes) == 0:
                g7_findings.append(
                    f"G7 Structural failure: all {spec_labels_count} text labels are missing from rendered SVG DOM"
                )

            # Check coordinates and clipping for text labels
            # Bounding box bounds: coordinates must be within [0, vp_width] and [0, vp_height]
            for txt_elem in text_nodes:
                elem_id = txt_elem.attrib.get("id", "anonymous")
                x_str = txt_elem.attrib.get("x")
                y_str = txt_elem.attrib.get("y")
                if x_str is not None and y_str is not None:
                    try:
                        x_val = float(x_str)
                        y_val = float(y_str)
                        # Padding threshold of 5px for clipping check
                        if (
                            x_val < 5.0
                            or x_val > (vp_width - 5.0)
                            or y_val < 5.0
                            or y_val > (vp_height - 5.0)
                        ):
                            g7_findings.append(
                                f"G7 Clipping failure: text element '{elem_id}' at ({x_val}, {y_val}) clipped outside viewport [0, {vp_width}]x[0, {vp_height}]"
                            )
                    except ValueError:
                        pass

        reports.append(
            VerificationStageResult(
                gate_id="G7",
                passed=len(g7_findings) == 0,
                findings=tuple(g7_findings),
                error_code=(
                    None if len(g7_findings) == 0 else "VISUAL_VERIFICATION_FAILED"
                ),
                detail_code=(
                    None if len(g7_findings) == 0 else "OUTPUT_STRUCTURE_INCOMPLETE"
                ),
            )
        )

        # --- G8: Visual Semantic Consistency ---
        g8_findings: list[str] = []

        # 1. Check problem_data constraints against question snapshot stem
        for c in problem_data.constraints:
            if isinstance(c, LengthConstraint) and c.source == "given":
                val_str = f"{int(c.value) if c.value.is_integer() else c.value}"
                if val_str not in snapshot.visual_source:
                    g8_findings.append(
                        f"G8 Consistency failure: given constraint '{c.id}' quantity '{val_str}' not found in question stem"
                    )
            elif isinstance(c, RightAngleConstraint) and c.source == "given":
                if c.vertex not in snapshot.visual_source:
                    g8_findings.append(
                        f"G8 Consistency failure: right angle vertex '{c.vertex}' not found in question stem"
                    )

        # 2. Check rendered output facts against constraints (Output consistency)
        if root is not None:
            # Collect all text content inside <text> elements
            rendered_labels: dict[str, str] = {}
            for elem in root.iter():
                if elem.tag.split("}")[-1] == "text":
                    elem_id = elem.attrib.get("id", "")
                    text_content = "".join(elem.itertext()).strip()
                    rendered_labels[elem_id] = text_content

            # Verify that every given length constraint is correctly reflected in the rendered label
            for c in problem_data.constraints:
                if isinstance(c, LengthConstraint) and c.source == "given":
                    expected_num = (
                        f"{int(c.value) if c.value.is_integer() else c.value}"
                    )
                    expected_unit = c.unit
                    # Find candidate element IDs for this segment in spec
                    bound_elem_ids = [
                        elem.id
                        for elem in spec.elements
                        if isinstance(elem, SegmentElement) and c.id in elem.bindings
                    ]
                    for seg_id in bound_elem_ids:
                        label_id = f"lbl_{seg_id}"
                        rendered_txt = rendered_labels.get(label_id)
                        if rendered_txt is not None:
                            # Extract numbers from rendered label
                            label_nums = re.findall(
                                r"\b\d+(?:[.,]\d+)?\b", rendered_txt
                            )
                            if expected_num not in label_nums:
                                g8_findings.append(
                                    f"G8 Consistency failure: rendered label '{label_id}' text '{rendered_txt}' does not match expected given constraint value '{expected_num}'"
                                )
                            # OUT-03: Verify unit matches expected unit (e.g. 3 cm vs 3 m)
                            if expected_unit and expected_unit not in rendered_txt:
                                g8_findings.append(
                                    f"G8 Consistency failure: rendered label '{label_id}' text '{rendered_txt}' missing expected unit '{expected_unit}'"
                                )
                        else:
                            g8_findings.append(
                                f"G8 Consistency failure: rendered label '{label_id}' for given segment '{seg_id}' is missing from output"
                            )

        reports.append(
            VerificationStageResult(
                gate_id="G8",
                passed=len(g8_findings) == 0,
                findings=tuple(g8_findings),
                error_code=None if len(g8_findings) == 0 else "CONSISTENCY_FAILED",
                detail_code=None if len(g8_findings) == 0 else "STEM_FACT_MISMATCH",
            )
        )

        # --- G9: Answer Leakage Prevention ---
        g9_findings: list[str] = []
        svg_text_content = render_result.output_bytes.decode("utf-8", errors="replace")

        # Extract numeric tokens from final answer
        final_ans = snapshot.final_answer.strip()
        ans_numbers: list[str] = re.findall(r"\b\d+(?:[.,]\d+)?\b", final_ans)

        # Forbidden targets
        forbidden_targets = {f_ref.target_id for f_ref in requirement.must_not_include}

        # 1. Check if final answer number appears in labels of unknown/forbidden target
        for num_str in ans_numbers:
            for ft in forbidden_targets:
                leak_patterns = [
                    rf"\b{re.escape(ft)}\s*=\s*{re.escape(num_str)}\b",
                    rf"\b{re.escape(ft[::-1])}\s*=\s*{re.escape(num_str)}\b",
                ]
                for lp in leak_patterns:
                    if re.search(lp, svg_text_content, re.IGNORECASE):
                        g9_findings.append(
                            f"G9 Answer leakage: final answer '{num_str}' explicitly exposed with target '{ft}' in rendered SVG"
                        )

        # 2. Deep XML Tree Scan: Inspect all nodes including <metadata>, <desc>, <title>, <text>, and attributes
        if root is not None:
            for elem in root.iter():
                clean_tag = elem.tag.split("}")[-1]
                node_text = "".join(elem.itertext()).strip()
                elem_id = elem.attrib.get("id", "")

                # OUT-04: Inspect attributes (e.g. data-answer, alt, title) for answer leakage
                for attr_name, attr_val in elem.attrib.items():
                    if attr_name == "id":
                        continue
                    for num_str in ans_numbers:
                        if num_str in attr_val and (
                            "answer" in attr_name.lower()
                            or "solution" in attr_name.lower()
                            or "val" in attr_name.lower()
                        ):
                            g9_findings.append(
                                f"G9 Answer leakage: final answer '{num_str}' exposed in attribute '{attr_name}' of <{clean_tag} id='{elem_id}'>: '{attr_val}'"
                            )

                # A. Metadata, desc, title, or note elements must not leak final answer or forbidden target values
                if clean_tag in ("metadata", "desc", "title") or "note" in elem_id:
                    for num_str in ans_numbers:
                        if num_str in node_text:
                            g9_findings.append(
                                f"G9 Answer leakage: final answer '{num_str}' exposed inside <{clean_tag} id='{elem_id}'>: '{node_text}'"
                            )

                # B. Inspect all <text> elements
                if clean_tag == "text":
                    for ft in forbidden_targets:
                        # If text is associated with forbidden target, it must not contain digits
                        if ft in elem_id or ft[::-1] in elem_id:
                            has_digits = any(
                                unicodedata.category(ch) in ("Nd", "No", "Nl")
                                for ch in node_text
                            ) or bool(re.search(r"\d", node_text))
                            if has_digits:
                                g9_findings.append(
                                    f"G9 Answer leakage: forbidden digits detected in unknown target label '{elem_id}': '{node_text}'"
                                )

                    # Check if final answer number appears in any generic annotation or text note
                    if (
                        "note" in elem_id
                        or "solution" in elem_id
                        or "answer" in elem_id
                    ):
                        for num_str in ans_numbers:
                            if num_str in node_text:
                                g9_findings.append(
                                    f"G9 Answer leakage: final answer '{num_str}' detected in text note '{elem_id}': '{node_text}'"
                                )

        reports.append(
            VerificationStageResult(
                gate_id="G9",
                passed=len(g9_findings) == 0,
                findings=tuple(g9_findings),
                error_code=None if len(g9_findings) == 0 else "ANSWER_LEAKAGE_DETECTED",
                detail_code=None if len(g9_findings) == 0 else "NUMERIC_ANSWER_EXPOSED",
            )
        )

        return tuple(reports)
