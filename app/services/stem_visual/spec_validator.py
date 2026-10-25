"""Spec Validator implementing G5 Visual Spec Validation Gate."""

from __future__ import annotations

import math
import re

from app.schemas.stem_visual import (
    LabelElement,
    LengthConstraint,
    PointElement,
    PointObject,
    PolylineElement,
    ProblemData,
    RightAngleConstraint,
    RightAngleMarkerElement,
    SegmentElement,
    SegmentObject,
    VisualRequirement,
    VisualSpec,
)
from app.services.stem_visual.templates import normalize_unit_length
from app.services.stem_visual_stages import SpecValidationResult, SpecValidatorProtocol

UNSAFE_LABEL_PATTERNS = [
    r"<script",
    r"javascript:",
    r"onclick",
    r"onerror",
    r"eval\(",
    r"http://",
    r"https://",
]


def parse_quantity_with_unit(text: str) -> tuple[float, str] | None:
    """Parse text containing quantity number and unit into (value, unit)."""
    if not text or not text.strip():
        return None
    match = re.search(
        r"^\s*([0-9]+(?:[.,][0-9]+)?)\s*(cm|mm|dm|m)?\s*$", text.strip(), re.IGNORECASE
    )
    if not match:
        return None
    val_str, unit_str = match.groups()
    try:
        val = float(val_str.replace(",", "."))
        if math.isnan(val) or math.isinf(val) or val <= 0:
            return None
    except (ValueError, OverflowError):
        return None
    unit = unit_str.lower() if unit_str else ""
    return val, unit


class DefaultSpecValidator(SpecValidatorProtocol):
    """Validator checking G5 schema constraints, non-executability, required elements, label consistency, and leakage."""

    def validate_spec(
        self,
        spec: VisualSpec,
        problem_data: ProblemData,
        requirement: VisualRequirement,
    ) -> SpecValidationResult:
        """Validate VisualSpec against G5 criteria."""
        findings: list[str] = []

        # 0. Problem Version & Scale Mode Alignment Check
        if spec.problem_version != problem_data.problem_version:
            findings.append(
                f"VisualSpec problem_version ({spec.problem_version}) does not match problem_data.problem_version ({problem_data.problem_version})"
            )
        if str(spec.scale_mode) != str(requirement.scale_mode):
            findings.append(
                f"VisualSpec scale_mode ({spec.scale_mode}) does not match requirement.scale_mode ({requirement.scale_mode})"
            )

        # 1. Primitive Allowlist, Element Inventory & ID Uniqueness
        allowed_types = (
            PointElement,
            SegmentElement,
            PolylineElement,
            LabelElement,
            RightAngleMarkerElement,
        )
        num_pts = sum(1 for e in spec.elements if isinstance(e, PointElement))
        num_segs = sum(1 for e in spec.elements if isinstance(e, SegmentElement))
        num_markers = sum(
            1 for e in spec.elements if isinstance(e, RightAngleMarkerElement)
        )

        if problem_data.domain == "math.geometry2d":
            has_right_angle = any(
                isinstance(c, RightAngleConstraint) for c in problem_data.constraints
            )
            expected_markers = 1 if has_right_angle else 0
            expected_total = 7 if has_right_angle else 8

            if (
                len(spec.elements) != expected_total
                or num_pts != 3
                or num_segs != 3
                or num_markers != expected_markers
                or (
                    not has_right_angle
                    and (
                        sum(isinstance(e, PolylineElement) for e in spec.elements) != 1
                        or sum(isinstance(e, LabelElement) for e in spec.elements) != 1
                    )
                )
            ):
                findings.append(
                    f"VisualSpec inventory count invalid: expected exactly 3 points, 3 segments, {expected_markers} right angle marker (total {expected_total} elements); got {num_pts} points, {num_segs} segments, {num_markers} markers (total {len(spec.elements)})"
                )
        elif problem_data.domain == "math.solid_geometry":
            if num_pts < 4 or num_segs < 6:
                findings.append(
                    f"VisualSpec inventory count invalid for solid geometry: expected at least 4 points and 6 segments, got {num_pts} points, {num_segs} segments"
                )
        elif problem_data.domain in ("math.function_graph", "math.variation_table"):
            if num_pts < 1 or num_segs < 2:
                findings.append(
                    f"VisualSpec inventory count invalid for {problem_data.domain}: expected at least 1 point and 2 segments, got {num_pts} points, {num_segs} segments"
                )

        seen_elem_ids: set[str] = set()
        for elem in spec.elements:
            if not isinstance(elem, allowed_types):
                findings.append(
                    f"Unsupported primitive element type '{type(elem).__name__}' in VisualSpec"
                )
            if elem.id in seen_elem_ids:
                findings.append(f"Duplicate element ID in VisualSpec: '{elem.id}'")
            seen_elem_ids.add(elem.id)

            # Point element label & binding verification
            if isinstance(elem, PointElement):
                p_name = elem.id.replace("p_", "")
                if problem_data.domain == "math.geometry2d":
                    if not elem.label or elem.label.strip() != p_name:
                        findings.append(
                            f"Point element '{elem.id}' label '{elem.label}' invalid: point label must match point name '{p_name}'"
                        )
                    if not elem.bindings or tuple(elem.bindings) != (p_name,):
                        findings.append(
                            f"Point element '{elem.id}' bindings invalid: expected exactly 1 binding matching point name '{p_name}', got {elem.bindings}"
                        )
                else:
                    if elem.label is not None and not elem.label.strip():
                        findings.append(
                            f"Point element '{elem.id}' label cannot be empty string"
                        )

        # 2. Viewport Layout Bounds Check
        layout = spec.layout
        if layout.width <= 0 or layout.width > 2048:
            findings.append(
                f"Invalid viewport width ({layout.width}), must be between 1 and 2048"
            )
        if layout.height <= 0 or layout.height > 2048:
            findings.append(
                f"Invalid viewport height ({layout.height}), must be between 1 and 2048"
            )

        # 3. Element Security & Reference Integrity
        point_elements = {
            elem.id: elem for elem in spec.elements if isinstance(elem, PointElement)
        }
        segment_elements = {
            elem.id: elem for elem in spec.elements if isinstance(elem, SegmentElement)
        }

        # Check Point & Label Coordinates against Viewport Bounds
        for elem in spec.elements:
            if isinstance(elem, PointElement) or getattr(elem, "type", None) == "label":
                x = getattr(elem, "x", None)
                y = getattr(elem, "y", None)
                if x is not None and y is not None:
                    if x < 0 or x > layout.width or y < 0 or y > layout.height:
                        findings.append(
                            f"Element '{elem.id}' coordinates ({x}, {y}) exceed viewport bounds ({layout.width}x{layout.height})"
                        )
            if isinstance(elem, PolylineElement):
                if any(
                    x < 0 or x > layout.width or y < 0 or y > layout.height
                    for x, y in elem.points
                ):
                    findings.append(f"Polyline '{elem.id}' exceeds viewport bounds")
                if all(
                    math.dist(elem.points[0], point) < 1e-4 for point in elem.points[1:]
                ):
                    findings.append(f"Polyline '{elem.id}' is degenerate")

            # Check label strings for unsafe executable code or URLs
            label_text = getattr(elem, "label", None) or getattr(elem, "text", None)
            if label_text:
                if len(label_text) > 200:
                    findings.append(
                        f"Label text in element '{elem.id}' exceeds max length of 200 characters"
                    )
                for pattern in UNSAFE_LABEL_PATTERNS:
                    if re.search(pattern, label_text, re.IGNORECASE):
                        findings.append(
                            f"Unsafe executable markup or URL detected in element '{elem.id}': '{label_text}'"
                        )

            # Reference integrity and non-zero length check for segments
            if isinstance(elem, SegmentElement):
                if elem.from_point not in point_elements:
                    findings.append(
                        f"Segment element '{elem.id}' references non-existent point '{elem.from_point}'"
                    )
                if elem.to_point not in point_elements:
                    findings.append(
                        f"Segment element '{elem.id}' references non-existent point '{elem.to_point}'"
                    )
                p1 = point_elements.get(elem.from_point)
                p2 = point_elements.get(elem.to_point)
                if p1 and p2:
                    dist_sq = (p1.x - p2.x) ** 2 + (p1.y - p2.y) ** 2
                    if dist_sq < 1e-4:
                        findings.append(
                            f"Segment '{elem.id}' has zero or near-zero length in coordinate space"
                        )

            # Reference integrity & perpendicularity check for right angle markers
            elif isinstance(elem, RightAngleMarkerElement):
                if elem.vertex not in point_elements:
                    findings.append(
                        f"Right angle marker '{elem.id}' references non-existent vertex '{elem.vertex}'"
                    )

                arm1_seg = segment_elements.get(elem.arm1)
                arm2_seg = segment_elements.get(elem.arm2)

                if not arm1_seg:
                    findings.append(
                        f"Right angle marker '{elem.id}' references non-existent arm1 segment '{elem.arm1}'"
                    )
                else:
                    if elem.vertex not in (arm1_seg.from_point, arm1_seg.to_point):
                        findings.append(
                            f"Right angle marker '{elem.id}' arm1 '{elem.arm1}' does not connect to vertex '{elem.vertex}'"
                        )

                if not arm2_seg:
                    findings.append(
                        f"Right angle marker '{elem.id}' references non-existent arm2 segment '{elem.arm2}'"
                    )
                else:
                    if elem.vertex not in (arm2_seg.from_point, arm2_seg.to_point):
                        findings.append(
                            f"Right angle marker '{elem.id}' arm2 '{elem.arm2}' does not connect to vertex '{elem.vertex}'"
                        )

                # Geometry check: arm vectors must be perpendicular
                v_pt = point_elements.get(elem.vertex)
                if v_pt and arm1_seg and arm2_seg:
                    p1_id = (
                        arm1_seg.from_point
                        if arm1_seg.to_point == elem.vertex
                        else arm1_seg.to_point
                    )
                    p2_id = (
                        arm2_seg.from_point
                        if arm2_seg.to_point == elem.vertex
                        else arm2_seg.to_point
                    )
                    p1 = point_elements.get(p1_id)
                    p2 = point_elements.get(p2_id)
                    if p1 and p2:
                        v1 = (p1.x - v_pt.x, p1.y - v_pt.y)
                        v2 = (p2.x - v_pt.x, p2.y - v_pt.y)
                        dot = v1[0] * v2[0] + v1[1] * v2[1]
                        mag1 = math.hypot(v1[0], v1[1])
                        mag2 = math.hypot(v2[0], v2[1])
                        is_projected_3d = any(
                            str(b).startswith("RA3D_") for b in elem.bindings
                        )
                        if (
                            not is_projected_3d
                            and mag1 * mag2 > 1e-4
                            and abs(dot) / (mag1 * mag2) > 0.05
                        ):
                            findings.append(
                                f"Right angle marker '{elem.id}' arms are not perpendicular in visual spec coordinate space"
                            )

        # 4. Strict Required Elements Check
        for req_ref in requirement.required_elements:
            target_id = req_ref.element_id
            target_type = req_ref.element_type
            found = False

            for elem in spec.elements:
                elem_bindings = getattr(elem, "bindings", ())
                id_matches = (
                    elem.id == target_id
                    or elem.id == f"p_{target_id}"
                    or elem.id == f"s_{target_id}"
                    or elem.id == f"ram_{target_id}"
                    or elem.id == f"label_{target_id}"
                    or target_id in elem_bindings
                )

                if id_matches:
                    if target_type == "point" and isinstance(elem, PointElement):
                        found = True
                        break
                    elif target_type == "segment" and isinstance(elem, SegmentElement):
                        found = True
                        break
                    elif target_type == "rightAngleMarker" and isinstance(
                        elem, RightAngleMarkerElement
                    ):
                        found = True
                        break
                    elif target_type == "label":
                        lbl_text = getattr(elem, "label", None) or getattr(
                            elem, "text", None
                        )
                        if lbl_text and lbl_text.strip():
                            found = True
                            break

            if not found:
                findings.append(
                    f"Required element '{target_id}' of type '{target_type}' is missing, typed incorrectly, or has empty label in VisualSpec"
                )

        # 5. Given Length Spec Consistency Check (Ensure spec labels match constraint quantity/unit)
        for c in problem_data.constraints:
            if isinstance(c, LengthConstraint) and c.source == "given":
                target_seg = c.target
                target_rev = c.target[::-1] if len(c.target) == 2 else c.target
                expected_meters = normalize_unit_length(c.value, c.unit)

                for elem in spec.elements:
                    elem_bindings = getattr(elem, "bindings", ())
                    is_bound = (
                        c.id in elem_bindings
                        or target_seg in elem_bindings
                        or target_rev in elem_bindings
                        or elem.id == f"s_{target_seg}"
                        or elem.id == f"s_{target_rev}"
                    )
                    if is_bound:
                        lbl_text = getattr(elem, "label", None) or getattr(
                            elem, "text", None
                        )
                        if lbl_text:
                            parsed = parse_quantity_with_unit(lbl_text)
                            if not parsed:
                                findings.append(
                                    f"Spec label for given length constraint '{c.id}' ('{lbl_text}') could not be parsed as a valid length quantity"
                                )
                            else:
                                lbl_val, lbl_unit = parsed
                                lbl_meters = normalize_unit_length(lbl_val, lbl_unit)
                                if not c.unit and lbl_unit:
                                    findings.append(
                                        f"Spec label for unitless length constraint '{c.id}' invents unit '{lbl_unit}'"
                                    )
                                if not math.isclose(
                                    lbl_meters, expected_meters, rel_tol=1e-3
                                ):
                                    findings.append(
                                        f"Spec label for given length constraint '{c.id}' ('{lbl_text}' = {lbl_meters}m) does not match validated constraint value ({c.value} {c.unit} = {expected_meters}m)"
                                    )

        # 6. Unified Semantic Target Resolution & Unknown Target Label Placeholder Check
        import unicodedata

        unknown_targets: set[str] = set()
        for u in problem_data.unknowns:
            unknown_targets.add(u.target)
            if len(u.target) == 2:
                unknown_targets.add(u.target[::-1])

        # Enforce requirement.must_not_include forbidden bindings
        forbidden_targets = {f_ref.target_id for f_ref in requirement.must_not_include}
        for f_ref in requirement.must_not_include:
            if len(f_ref.target_id) == 2:
                forbidden_targets.add(f_ref.target_id[::-1])

        for elem in spec.elements:
            elem_bindings = set(getattr(elem, "bindings", ()))
            lbl_text = getattr(elem, "label", None) or getattr(elem, "text", None)

            # Resolve semantic target from element ID, endpoints, or bindings
            is_unknown_element = any(ut in elem_bindings for ut in unknown_targets)
            target_name = next(
                (ut for ut in unknown_targets if ut in elem_bindings), None
            )
            if not is_unknown_element:
                elem_target = (
                    elem.id.replace("s_", "").replace("p_", "").replace("label_", "")
                )
                if elem_target in unknown_targets:
                    is_unknown_element = True
                    target_name = elem_target
                elif isinstance(elem, SegmentElement):
                    seg_name1 = f"{elem.from_point}{elem.to_point}".replace("p_", "")
                    seg_name2 = f"{elem.to_point}{elem.from_point}".replace("p_", "")
                    if seg_name1 in unknown_targets:
                        is_unknown_element = True
                        target_name = seg_name1
                    elif seg_name2 in unknown_targets:
                        is_unknown_element = True
                        target_name = seg_name2

            if is_unknown_element:
                # Require explicit binding on unknown target elements
                if not any(ut in elem_bindings for ut in unknown_targets):
                    findings.append(
                        f"Element '{elem.id}' representing unknown target is missing required semantic binding in VisualSpec"
                    )

                # Unknown target label role MUST be an allowed nonempty placeholder grammar only (§15.11.E / C09)
                t_str = target_name or "BC"
                allowed_placeholders = {"?", f"{t_str} = ?", f"{t_str[::-1]} = ?"}
                if not lbl_text or not lbl_text.strip():
                    findings.append(
                        f"Unknown target segment '{elem.id}' label is missing or empty; required nonempty placeholder: {sorted(allowed_placeholders)}"
                    )
                else:
                    has_digits = any(
                        unicodedata.category(ch) in ("Nd", "No", "Nl")
                        for ch in lbl_text
                    ) or bool(re.search(r"\d", lbl_text))
                    if lbl_text.strip() not in allowed_placeholders or has_digits:
                        findings.append(
                            f"Forbidden answer leakage or invalid label role for unknown target segment '{elem.id}': '{lbl_text}' exposes numeric answer value or is not an allowed unknown placeholder"
                        )

            # Check general forbidden targets from requirement.must_not_include
            if lbl_text:
                for ft in forbidden_targets:
                    if (ft in elem_bindings or ft in elem.id) and (
                        any(
                            unicodedata.category(ch) in ("Nd", "No", "Nl")
                            for ch in lbl_text
                        )
                        or bool(re.search(r"\d", lbl_text))
                    ):
                        findings.append(
                            f"Forbidden element label '{lbl_text}' exposes numeric answer value for forbidden target '{ft}'"
                        )

        # 7. Closed Inventory, Topology, Binding Validity & Bijection Check
        if problem_data.objects and problem_data.domain == "math.geometry2d":
            known_object_ids = {o.id for o in problem_data.objects}
            known_constraint_ids = {c.id for c in problem_data.constraints}
            known_point_ids = {
                o.id for o in problem_data.objects if isinstance(o, PointObject)
            }
            known_segment_objs = [
                o for o in problem_data.objects if isinstance(o, SegmentObject)
            ]

            expected_segment_keys: set[tuple[str, str]] = {
                (min(s_obj.endpoints), max(s_obj.endpoints))
                for s_obj in known_segment_objs
            }

            given_constraint_map: dict[tuple[str, str], LengthConstraint] = {}
            for c in problem_data.constraints:
                if isinstance(c, LengthConstraint) and c.source == "given":
                    t = c.target
                    if len(t) == 2:
                        given_constraint_map[(t[0], t[1])] = c
                        given_constraint_map[(t[1], t[0])] = c
                    given_constraint_map[(c.id, "")] = c

            known_unknown_targets = {u.target for u in problem_data.unknowns}
            for u in problem_data.unknowns:
                if len(u.target) == 2:
                    known_unknown_targets.add(u.target[::-1])

            allowed_bindings = (
                known_object_ids
                | known_constraint_ids
                | known_point_ids
                | known_unknown_targets
                | {f"p_{p}" for p in known_point_ids}
                | {f"s_{s.id}" for s in known_segment_objs}
                | {s.id for s in known_segment_objs}
                | {s.id[::-1] for s in known_segment_objs if len(s.id) == 2}
            )

            # 1. Validate EVERY binding string against recognized references
            for elem in spec.elements:
                for b in elem.bindings:
                    b_clean = (
                        b.replace("p_", "")
                        .replace("s_", "")
                        .replace("ram_", "")
                        .replace("c_", "")
                        .replace("label_", "")
                    )
                    if b not in allowed_bindings and b_clean not in allowed_bindings:
                        findings.append(
                            f"Element '{elem.id}' contains unrecognized or nonexistent binding reference '{b}'"
                        )

            # 2. Typed reference & role cardinality check (§15.11.E / C07)
            for elem in spec.elements:
                if isinstance(elem, PointElement):
                    clean_p = elem.id.replace("p_", "")
                    if clean_p not in known_point_ids:
                        findings.append(
                            f"Unowned point element '{elem.id}' in VisualSpec not present in problem inventory"
                        )
                    if len(elem.bindings) != 1 or elem.bindings[0] != clean_p:
                        findings.append(
                            f"Point element '{elem.id}' must have exactly 1 binding matching point ID '{clean_p}', got {elem.bindings}"
                        )
                elif isinstance(elem, RightAngleMarkerElement):
                    if (
                        len(elem.bindings) != 1
                        or elem.bindings[0] not in known_constraint_ids
                    ):
                        findings.append(
                            f"Right angle marker '{elem.id}' must have exactly 1 binding referencing right angle constraint ID, got {elem.bindings}"
                        )
                elif isinstance(elem, SegmentElement):
                    p1_id = elem.from_point.replace("p_", "")
                    p2_id = elem.to_point.replace("p_", "")
                    elem_seg_key = tuple(sorted([p1_id, p2_id]))
                    bound_seg_obj = next(
                        (
                            s
                            for s in known_segment_objs
                            if tuple(sorted(s.endpoints)) == elem_seg_key
                        ),
                        None,
                    )
                    expected_seg_id = (
                        bound_seg_obj.id if bound_seg_obj else f"{p1_id}{p2_id}"
                    )

                    matching_length_c = given_constraint_map.get((p1_id, p2_id))
                    if matching_length_c:
                        # Given leg segment: exactly 1 segment ObjectRef + exactly 1 length ConstraintRef
                        expected_bindings = (expected_seg_id, matching_length_c.id)
                        if (
                            set(elem.bindings) != set(expected_bindings)
                            or len(elem.bindings) != 2
                        ):
                            findings.append(
                                f"Given leg segment '{elem.id}' must have exactly 2 bindings: segment ID '{expected_seg_id}' and length constraint ID '{matching_length_c.id}', got {elem.bindings}"
                            )
                    else:
                        # Unknown hypotenuse segment: exactly 1 segment ObjectRef (no length constraint ref)
                        if (
                            len(elem.bindings) != 1
                            or elem.bindings[0] != expected_seg_id
                        ):
                            findings.append(
                                f"Unknown hypotenuse segment '{elem.id}' must have exactly 1 binding matching segment ID '{expected_seg_id}', got {elem.bindings}"
                            )

            # Validate 1-to-1 Mapping and Bijection of Segment Elements
            resolved_segment_keys: set[tuple[str, str]] = set()

            for elem in spec.elements:
                if isinstance(elem, SegmentElement):
                    p1_id = elem.from_point.replace("p_", "")
                    p2_id = elem.to_point.replace("p_", "")
                    if p1_id == p2_id:
                        findings.append(
                            f"Segment element '{elem.id}' has identical endpoints '{p1_id}'"
                        )
                        continue

                    elem_seg_key = tuple(sorted([p1_id, p2_id]))

                    # Resolve segment owner from bindings or element ID
                    bound_seg_id = next(
                        (
                            b
                            for b in elem.bindings
                            if b in known_object_ids
                            or b.replace("s_", "") in known_object_ids
                        ),
                        None,
                    )
                    if not bound_seg_id:
                        seg_clean = elem.id.replace("s_", "")
                        if seg_clean in known_object_ids:
                            bound_seg_id = seg_clean

                    if bound_seg_id:
                        seg_clean = bound_seg_id.replace("s_", "")
                        bound_seg_obj = next(
                            (
                                s
                                for s in known_segment_objs
                                if s.id == bound_seg_id or s.id == seg_clean
                            ),
                            None,
                        )
                        if bound_seg_obj:
                            b_e1, b_e2 = bound_seg_obj.endpoints
                            expected_key = tuple(sorted([b_e1, b_e2]))
                            if elem_seg_key != expected_key:
                                findings.append(
                                    f"Segment element '{elem.id}' topology mismatch: endpoints ({p1_id}, {p2_id}) do not match bound problem segment '{bound_seg_obj.id}' endpoints ({b_e1}, {b_e2})"
                                )

                    if elem_seg_key in resolved_segment_keys:
                        findings.append(
                            f"Duplicate segment element topology in VisualSpec for segment key {elem_seg_key}"
                        )
                    resolved_segment_keys.add((elem_seg_key[0], elem_seg_key[1]))

                    # Label Ownership & Given Length Value Match Check
                    lbl_text = elem.label
                    if lbl_text:
                        parsed = parse_quantity_with_unit(lbl_text)
                        if parsed:
                            lbl_val, lbl_unit = parsed
                            lbl_meters = normalize_unit_length(lbl_val, lbl_unit)

                            matching_constraint = given_constraint_map.get(
                                (p1_id, p2_id)
                            ) or next(
                                (
                                    c
                                    for c in problem_data.constraints
                                    if isinstance(c, LengthConstraint)
                                    and c.source == "given"
                                    and c.id in elem.bindings
                                ),
                                None,
                            )

                            if not matching_constraint:
                                findings.append(
                                    f"Segment label '{lbl_text}' on '{elem.id}' has numeric quantity but no given length constraint for segment ({p1_id}, {p2_id})"
                                )
                            else:
                                expected_meters = normalize_unit_length(
                                    matching_constraint.value, matching_constraint.unit
                                )
                                if not matching_constraint.unit and lbl_unit:
                                    findings.append(
                                        f"Segment label '{lbl_text}' invents a unit for unitless constraint '{matching_constraint.id}'"
                                    )
                                if not math.isclose(
                                    lbl_meters, expected_meters, rel_tol=1e-3
                                ):
                                    findings.append(
                                        f"Segment label '{lbl_text}' ({lbl_meters}m) on '{elem.id}' does not match given constraint value ({matching_constraint.value} {matching_constraint.unit} = {expected_meters}m)"
                                    )

            if expected_segment_keys and resolved_segment_keys != expected_segment_keys:
                missing_keys = expected_segment_keys - resolved_segment_keys
                findings.append(
                    f"VisualSpec segments do not form a 1-to-1 bijection with problem segments: missing semantic segment key(s) {missing_keys}"
                )

        if findings:
            return SpecValidationResult(
                is_valid=False,
                validated_spec=None,
                findings=tuple(findings),
                error_code="SPEC_INVALID",
                detail_code="VISUAL_SPEC_VALIDATION_FAILED",
            )

        return SpecValidationResult(
            is_valid=True,
            validated_spec=spec.model_copy(deep=True),
        )
