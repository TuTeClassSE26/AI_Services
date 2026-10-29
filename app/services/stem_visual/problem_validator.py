"""Problem Validator implementing G3 Problem Data Validation Gate."""

from __future__ import annotations

import hashlib
import json
import math
import re

from app.schemas.stem_visual import (
    AngleValueConstraint,
    FinalQuestionSnapshot,
    LengthConstraint,
    PointObject,
    ProblemData,
    RightAngleConstraint,
    SegmentObject,
    TriangleObject,
)
from app.services.stem_visual.templates import normalize_unit_length
from app.services.stem_visual_stages import (
    ProblemValidationResult,
    ProblemValidatorProtocol,
)


def compute_canonical_problem_hash(data: ProblemData) -> str:
    """Compute deterministic SHA-256 canonical hash of ProblemData."""
    canonical_dict = {
        "schemaVersion": data.schema_version,
        "problemVersion": data.problem_version,
        "domain": data.domain,
        "objects": [obj.model_dump(by_alias=True) for obj in data.objects],
        "constraints": [c.model_dump(by_alias=True) for c in data.constraints],
        "unknowns": [u.model_dump(by_alias=True) for u in data.unknowns],
        "claims": [cl.model_dump(by_alias=True) for cl in data.claims],
        "functionCoefficients": data.function_coefficients,
        "graphFunctionType": data.graph_function_type,
        "graphGivenPoint": data.graph_given_point,
        "graphGivenLine": data.graph_given_line,
        "graphTangentRequested": data.graph_tangent_requested,
        "graphIntersectionsRequested": data.graph_intersections_requested,
        "variationColumns": data.variation_columns,
        "coordinatePoints": data.coordinate_points,
        "visualTemplate": data.visual_template,
        "linearRegion": data.linear_region,
        "linearSystem": data.linear_system,
        "schematicKind": data.schematic_kind,
        "unitCircleAngle": data.unit_circle_angle,
        "wheelData": data.wheel_data,
        "conicData": data.conic_data,
        "lineCircleData": data.line_circle_data,
        "numberLineData": data.number_line_data,
        "numberLineOperation": data.number_line_operation,
        "numberLineResult": data.number_line_result,
        "vennData": data.venn_data,
        "vennCardinality": data.venn_cardinality,
        "spatialRelationData": data.spatial_relation_data,
        "conicChord": (
            data.conic_chord.model_dump(by_alias=True) if data.conic_chord else None
        ),
        "graphExpression": data.graph_expression,
        "graphDomainInterval": data.graph_domain_interval,
        "graphRationalCoefficients": data.graph_rational_coefficients,
        "signQuadratic": data.sign_quadratic,
        "signGraphRequested": data.sign_graph_requested,
        "signNumberLineRequested": data.sign_number_line_requested,
        "sectionData": data.section_data,
        "rationalSign": data.rational_sign,
        "piecewiseData": data.piecewise_data,
        "transformedConic": data.transformed_conic,
        "arbitrarySection": data.arbitrary_section,
    }
    encoded = json.dumps(canonical_dict, sort_keys=True, ensure_ascii=False).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


class DefaultProblemValidator(ProblemValidatorProtocol):
    """Validator verifying G3 problem constraints, non-degeneracy, and reference integrity."""

    def validate_problem(
        self,
        snapshot: FinalQuestionSnapshot,
        candidate_data: ProblemData,
    ) -> ProblemValidationResult:
        """Validate candidate ProblemData against G3 criteria."""
        findings: list[str] = []

        # 0. Snapshot Version Alignment & Template Completeness Check
        if candidate_data.problem_version != snapshot.question_version:
            findings.append(
                f"Problem version mismatch: candidate_data.problem_version ({candidate_data.problem_version}) does not match snapshot.question_version ({snapshot.question_version})"
            )

        num_points = sum(
            1 for o in candidate_data.objects if isinstance(o, PointObject)
        )
        num_segments = sum(
            1 for o in candidate_data.objects if isinstance(o, SegmentObject)
        )
        num_triangles = sum(
            1 for o in candidate_data.objects if isinstance(o, TriangleObject)
        )
        num_given_lengths = sum(
            1
            for c in candidate_data.constraints
            if isinstance(c, LengthConstraint) and c.source == "given"
        )
        num_right_angles = sum(
            1 for c in candidate_data.constraints if isinstance(c, RightAngleConstraint)
        )
        num_angle_values = sum(
            1 for c in candidate_data.constraints if isinstance(c, AngleValueConstraint)
        )
        num_angles = num_right_angles + num_angle_values

        if candidate_data.domain == "math.geometry2d":
            if (
                len(candidate_data.objects) != 7
                or num_points != 3
                or num_segments != 3
                or num_triangles != 1
            ):
                findings.append(
                    f"Candidate ProblemData objects inventory invalid for 2D Triangle: expected exactly 3 points, 3 segments, 1 triangle (total 7 objects); got {num_points} points, {num_segments} segments, {num_triangles} triangles, total {len(candidate_data.objects)} objects"
                )

            if (
                len(candidate_data.constraints) != 3
                or num_given_lengths != 2
                or num_angles != 1
            ):
                findings.append(
                    f"Candidate ProblemData constraints inventory invalid for 2D Triangle: expected 2 given length constraints and 1 angle constraint (total 3); got {num_given_lengths} given lengths, {num_angles} angles, total {len(candidate_data.constraints)} constraints"
                )

            allowed_unknown_counts = (
                (0, 1)
                if candidate_data.visual_template == "general_triangle_v1"
                else (1,)
            )
            if len(candidate_data.unknowns) not in allowed_unknown_counts:
                findings.append(
                    f"Candidate ProblemData must contain {allowed_unknown_counts} unknown target(s), got {len(candidate_data.unknowns)}"
                )
        elif candidate_data.domain == "math.solid_geometry":
            if num_points < 4 or num_segments < 6:
                findings.append(
                    f"Solid geometry objects inventory invalid: expected at least 4 points and 6 segments, got {num_points} points and {num_segments} segments"
                )
            if len(candidate_data.unknowns) != 1:
                findings.append(
                    f"Candidate ProblemData must contain exactly 1 unknown target, got {len(candidate_data.unknowns)}"
                )
        elif candidate_data.domain == "math.function_graph":
            if num_points < 1 or num_segments < 2:
                findings.append(
                    f"{candidate_data.domain} objects inventory invalid: expected at least 1 point and 2 segments"
                )
            if len(candidate_data.unknowns) != 1:
                findings.append(
                    f"Candidate ProblemData must contain exactly 1 unknown target, got {len(candidate_data.unknowns)}"
                )
            if candidate_data.function_coefficients is None:
                findings.append("Function graph coefficients are missing")
            from app.services.stem_visual.templates.function_graph import (
                parse_function_graph_evidence,
            )

            evidence = parse_function_graph_evidence(snapshot.visual_source)
            if (
                evidence.match_status.value != "SUPPORTED"
                or candidate_data.function_coefficients
                != (evidence.a, evidence.b, evidence.c)
                or candidate_data.graph_function_type != evidence.function_type
                or candidate_data.graph_given_point != evidence.given_point
                or candidate_data.graph_given_line != evidence.given_line
                or candidate_data.graph_tangent_requested != evidence.tangent_requested
                or candidate_data.graph_intersections_requested
                != evidence.intersections_requested
            ):
                findings.append("Function graph facts do not match the question stem")
        elif candidate_data.domain == "math.variation_table":
            if len(candidate_data.variation_columns) != 3:
                findings.append(
                    "Quadratic variation table requires three parsed columns"
                )
        elif candidate_data.domain in (
            "math.coordinate_plane",
            "math.vector_coordinate",
            "math.coordinate_space",
        ):
            from app.services.stem_visual.templates.coordinate import (
                parse_coordinate_evidence,
            )

            coord_ev = parse_coordinate_evidence(snapshot.visual_source)
            if (
                coord_ev.match_status.value != "SUPPORTED"
                or candidate_data.coordinate_points != coord_ev.points
                or candidate_data.visual_template != coord_ev.template_id
            ):
                findings.append(
                    "Coordinate diagram facts do not match the question stem"
                )
        elif candidate_data.domain == "math.linear_region":
            from app.services.stem_visual.templates.linear_region import (
                parse_linear_region_evidence,
            )

            lr_ev = parse_linear_region_evidence(snapshot.visual_source)
            if (
                lr_ev.match_status.value != "SUPPORTED"
                or candidate_data.linear_region
                != (lr_ev.a, lr_ev.b, lr_ev.c, lr_ev.operator)
            ):
                findings.append("Linear region facts do not match the question stem")
        elif candidate_data.domain == "math.linear_system":
            from app.services.stem_visual.templates.linear_region import (
                parse_linear_system_evidence,
            )

            ls_ev = parse_linear_system_evidence(snapshot.visual_source)
            if (
                ls_ev.match_status.value != "SUPPORTED"
                or candidate_data.linear_system != ls_ev.inequalities
            ):
                findings.append("Linear system facts do not match the question stem")
        elif candidate_data.domain == "math.arbitrary_section":
            from app.services.stem_visual.templates.arbitrary_section import (
                parse_arbitrary_section,
            )

            as_ev = parse_arbitrary_section(snapshot.visual_source)
            if (
                as_ev.match_status.value != "SUPPORTED"
                or candidate_data.arbitrary_section != as_ev.data
            ):
                findings.append("Section plane facts do not match the question stem")
        elif candidate_data.domain == "math.rational_sign":
            from app.services.stem_visual.templates.advanced import parse_rational_sign

            rs_ev = parse_rational_sign(snapshot.visual_source)
            if (
                rs_ev.match_status.value != "SUPPORTED"
                or candidate_data.rational_sign != rs_ev.coefficients
            ):
                findings.append("Rational sign facts do not match the question stem")
        elif candidate_data.domain == "math.piecewise_graph":
            from app.services.stem_visual.templates.advanced import parse_piecewise

            pw_ev = parse_piecewise(snapshot.visual_source)
            if (
                pw_ev.match_status.value != "SUPPORTED"
                or candidate_data.piecewise_data != pw_ev.data
            ):
                findings.append("Piecewise graph facts do not match the question stem")
        elif candidate_data.domain == "math.transformed_conic":
            from app.services.stem_visual.templates.advanced import (
                parse_transformed_conic,
            )

            tc_ev = parse_transformed_conic(snapshot.visual_source)
            if (
                tc_ev.match_status.value != "SUPPORTED"
                or candidate_data.transformed_conic != tc_ev.data
            ):
                findings.append("Conic transformation does not match the question stem")
        elif candidate_data.domain == "math.line_circle":
            from app.services.stem_visual.templates.line_circle import (
                parse_line_circle_evidence,
            )

            line_circle_evidence = parse_line_circle_evidence(snapshot.visual_source)
            if (
                line_circle_evidence.match_status.value != "SUPPORTED"
                or candidate_data.line_circle_data
                != (line_circle_evidence.lines, line_circle_evidence.circle)
            ):
                findings.append(
                    "Line and circle equations do not match the question stem"
                )
        elif candidate_data.domain == "math.number_line":
            from app.services.stem_visual.templates.number_line import (
                parse_number_line_evidence,
            )

            number_line_evidence = parse_number_line_evidence(snapshot.visual_source)
            if (
                number_line_evidence.match_status.value != "SUPPORTED"
                or candidate_data.number_line_data
                != (
                    number_line_evidence.mode,
                    number_line_evidence.values,
                    number_line_evidence.closed,
                )
                or candidate_data.number_line_operation
                != (
                    number_line_evidence.operation
                    if snapshot.carries_figure_data
                    else ""
                )
                or candidate_data.number_line_result
                != (number_line_evidence.result if snapshot.carries_figure_data else ())
            ):
                findings.append("Number line values do not match the question stem")
        elif candidate_data.domain == "math.venn":
            from app.services.stem_visual.templates.venn import parse_venn_evidence

            venn_evidence = parse_venn_evidence(snapshot.visual_source)
            if (
                venn_evidence.match_status.value != "SUPPORTED"
                or candidate_data.venn_data
                != (
                    venn_evidence.sets,
                    venn_evidence.region if snapshot.carries_figure_data else "",
                )
            ):
                findings.append("Venn region does not match the question stem")
        elif candidate_data.domain == "math.venn_cardinality":
            from app.services.stem_visual.templates.venn_cardinality import (
                parse_venn_cardinality_evidence,
            )

            count_evidence = parse_venn_cardinality_evidence(snapshot.visual_source)
            if (
                count_evidence.match_status.value != "SUPPORTED"
                or candidate_data.venn_cardinality != count_evidence.counts
            ):
                findings.append("Venn given cardinalities do not match the question")
        elif candidate_data.domain == "math.spatial_relations":
            from app.services.stem_visual.templates.spatial_relations import (
                parse_spatial_relations_evidence,
            )

            spatial_evidence = parse_spatial_relations_evidence(snapshot.visual_source)
            if (
                spatial_evidence.match_status.value != "SUPPORTED"
                or candidate_data.spatial_relation_data
                != (
                    spatial_evidence.base,
                    spatial_evidence.midpoints,
                    spatial_evidence.height_sa,
                    spatial_evidence.right_base_a,
                    spatial_evidence.lengths,
                )
            ):
                findings.append(
                    "Spatial relation givens do not match the question stem"
                )
        elif candidate_data.domain == "math.conic":
            from app.services.stem_visual.templates.conic import parse_conic_evidence

            conic_ev = parse_conic_evidence(snapshot.visual_source)
            if (
                conic_ev.match_status.value != "SUPPORTED"
                or candidate_data.conic_data != (conic_ev.kind, *conic_ev.parameters)
            ):
                findings.append("Conic parameters do not match the question stem")
            if candidate_data.conic_chord != conic_ev.chord_data:
                findings.append("Conic chord data does not match the question stem")
        elif candidate_data.domain == "math.extended_graph":
            from app.services.stem_visual.templates.extended_graph import (
                parse_extended_graph_evidence,
            )

            eg_ev = parse_extended_graph_evidence(snapshot.visual_source)
            from app.services.stem_visual.templates.extended_graph import (
                parse_graph_family,
            )

            expected_expression = eg_ev.expression
            expected_family: tuple[str, ...] = ()
            family = parse_graph_family(snapshot.visual_source, eg_ev.expression)
            if family is not None:
                expected_expression, expected_family = family
            if (
                eg_ev.match_status.value != "SUPPORTED"
                or candidate_data.graph_expression != expected_expression
                or candidate_data.graph_family_expressions != expected_family
                or candidate_data.graph_domain_interval != eg_ev.domain_interval
                or candidate_data.graph_rational_coefficients
                != eg_ev.rational_coefficients
            ):
                findings.append("Graph expression does not match the question stem")
        elif candidate_data.domain == "math.sign_table":
            from app.services.stem_visual.templates.sign_table import (
                parse_sign_table_evidence,
            )

            st_ev = parse_sign_table_evidence(snapshot.visual_source)
            if (
                st_ev.match_status.value != "SUPPORTED"
                or candidate_data.sign_quadratic != st_ev.coefficients
                or candidate_data.sign_graph_requested != st_ev.graph_requested
                or candidate_data.sign_number_line_requested
                != st_ev.number_line_requested
            ):
                findings.append(
                    "Sign table coefficients do not match the question stem"
                )
        elif candidate_data.domain == "math.tetrahedron_section":
            from app.services.stem_visual.templates.section_tetrahedron import (
                parse_tetrahedron_section_evidence,
            )

            ts_ev = parse_tetrahedron_section_evidence(snapshot.visual_source)
            if (
                ts_ev.match_status.value != "SUPPORTED"
                or candidate_data.section_data != (*ts_ev.vertices, *ts_ev.midpoints)
            ):
                findings.append("Section midpoints do not match the question stem")
        elif candidate_data.domain == "math.schematic_geometry":
            from app.services.stem_visual.templates.schematic import (
                parse_schematic_evidence,
            )

            sch_ev = parse_schematic_evidence(snapshot.visual_source)
            if (
                sch_ev.match_status.value != "SUPPORTED"
                or candidate_data.schematic_kind != sch_ev.kind
            ):
                findings.append("Schematic type does not match the question stem")
        elif candidate_data.domain == "math.round_schematic":
            from app.services.stem_visual.templates.round_schematic import (
                parse_round_schematic_evidence,
            )

            rsch_ev = parse_round_schematic_evidence(snapshot.visual_source)
            if (
                rsch_ev.match_status.value != "SUPPORTED"
                or candidate_data.schematic_kind != rsch_ev.kind
                or candidate_data.unit_circle_angle != rsch_ev.angle_degrees
                or candidate_data.wheel_data != rsch_ev.wheel_data
            ):
                findings.append("Round schematic type does not match the question stem")

        # 1. Constraint ID Uniqueness & Object ID Uniqueness Check
        constraint_ids: set[str] = set()
        for c in candidate_data.constraints:
            if c.id in constraint_ids:
                findings.append(
                    f"Duplicate constraint ID detected in ProblemData: '{c.id}'"
                )
            constraint_ids.add(c.id)

        object_ids: set[str] = set()
        for obj in candidate_data.objects:
            if obj.id in object_ids:
                findings.append(f"Duplicate object ID detected: '{obj.id}'")
            object_ids.add(obj.id)

        point_ids = {
            obj.id for obj in candidate_data.objects if isinstance(obj, PointObject)
        }
        segment_ids = {
            obj.id for obj in candidate_data.objects if isinstance(obj, SegmentObject)
        }
        triangle_ids = {
            obj.id for obj in candidate_data.objects if isinstance(obj, TriangleObject)
        }

        # 2. Topology & Reference Integrity for Objects
        for obj in candidate_data.objects:
            if isinstance(obj, SegmentObject):
                p1, p2 = obj.endpoints
                if p1 not in point_ids or p2 not in point_ids:
                    findings.append(
                        f"Segment '{obj.id}' references non-existent endpoint(s): {obj.endpoints}"
                    )
                if p1 == p2:
                    findings.append(
                        f"Degenerate zero-length segment '{obj.id}' with identical endpoints"
                    )

                # Verify segment ID matches its endpoints topology
                if len(obj.id) == 2:
                    expected_e1, expected_e2 = obj.id[0], obj.id[1]
                    if (p1, p2) != (expected_e1, expected_e2) and (p1, p2) != (
                        expected_e2,
                        expected_e1,
                    ):
                        findings.append(
                            f"Segment '{obj.id}' endpoint topology mismatch: object ID '{obj.id}' does not match declared endpoints ({p1}, {p2})"
                        )

            elif isinstance(obj, TriangleObject):
                vertices = set(obj.vertices)
                if len(vertices) < 3:
                    findings.append(
                        f"Degenerate triangle '{obj.id}' with duplicate vertices: {obj.vertices}"
                    )
                for v in obj.vertices:
                    if v not in point_ids:
                        findings.append(
                            f"Triangle '{obj.id}' references non-existent vertex '{v}'"
                        )

        # 3. Topology & Reference Integrity for Constraints & Unknowns
        length_targets: dict[str, float] = {}
        given_leg_targets: set[tuple[str, str]] = set()

        right_constraint = next(
            (
                c
                for c in candidate_data.constraints
                if isinstance(c, RightAngleConstraint)
            ),
            None,
        )
        tri_object = next(
            (o for o in candidate_data.objects if isinstance(o, TriangleObject)), None
        )

        if right_constraint and tri_object:
            if str(getattr(right_constraint, "source", "given")) != "given":
                findings.append(
                    f"Right angle constraint '{right_constraint.id}' must have source='given', got '{getattr(right_constraint, 'source', None)}'"
                )

            v_right = right_constraint.vertex
            if v_right not in tri_object.vertices:
                findings.append(
                    f"Right angle vertex '{v_right}' is not a vertex of triangle {tri_object.vertices}"
                )

            if len(right_constraint.arms) != 2:
                findings.append(
                    f"Right angle constraint '{right_constraint.id}' must have exactly 2 arms, got {len(right_constraint.arms)}"
                )
            else:
                arm1_raw = right_constraint.arms[0]
                arm2_raw = right_constraint.arms[1]
                arm1_key = (
                    tuple(sorted([arm1_raw[0], arm1_raw[1]]))
                    if len(arm1_raw) == 2
                    else (arm1_raw, "")
                )
                arm2_key = (
                    tuple(sorted([arm2_raw[0], arm2_raw[1]]))
                    if len(arm2_raw) == 2
                    else (arm2_raw, "")
                )

                if arm1_key == arm2_key or arm1_raw == arm2_raw:
                    findings.append(
                        f"Right angle constraint '{right_constraint.id}' arms must be distinct, got duplicate arms: {right_constraint.arms}"
                    )

            # Verify right angle arms connect to right_v
            for arm in right_constraint.arms:
                arm_seg = next(
                    (
                        o
                        for o in candidate_data.objects
                        if isinstance(o, SegmentObject)
                        and (o.id == arm or o.id == arm[::-1])
                    ),
                    None,
                )
                if not arm_seg or v_right not in arm_seg.endpoints:
                    findings.append(
                        f"Right angle marker arm '{arm}' does not connect to right angle vertex '{v_right}'"
                    )

        for c in candidate_data.constraints:
            if isinstance(c, LengthConstraint):
                target_rev = c.target[::-1] if len(c.target) == 2 else c.target
                if c.target not in segment_ids and target_rev not in segment_ids:
                    findings.append(
                        f"Length constraint '{c.id}' references non-existent segment '{c.target}'"
                    )

                if c.source == "given":
                    seg_key = (
                        tuple(sorted([c.target[0], c.target[1]]))
                        if len(c.target) == 2
                        else (c.target, "")
                    )
                    if seg_key in given_leg_targets:
                        findings.append(
                            f"Duplicate given length constraint target detected for segment '{c.target}'"
                        )
                    given_leg_targets.add((seg_key[0], seg_key[1]))

                if c.value <= 0 or math.isnan(c.value) or math.isinf(c.value):
                    findings.append(
                        f"Invalid non-positive or non-finite length value in constraint '{c.id}': {c.value}"
                    )

                try:
                    normalized_val = normalize_unit_length(c.value, c.unit)
                except ValueError as ve:
                    findings.append(f"Invalid unit in length constraint '{c.id}': {ve}")
                    continue

                existing_key = (
                    c.target
                    if c.target in length_targets
                    else (target_rev if target_rev in length_targets else None)
                )
                if existing_key:
                    if not math.isclose(
                        length_targets[existing_key], normalized_val, rel_tol=1e-4
                    ):
                        findings.append(
                            f"Conflicting length constraints for segment '{c.target}': normalized values {length_targets[existing_key]}m vs {normalized_val}m"
                        )
                else:
                    length_targets[c.target] = normalized_val

            elif isinstance(c, RightAngleConstraint):
                if c.vertex not in point_ids:
                    findings.append(
                        f"Right angle constraint '{c.id}' references non-existent vertex '{c.vertex}'"
                    )
                for arm in c.arms:
                    arm_rev = arm[::-1] if len(arm) == 2 else arm
                    if arm not in segment_ids and arm_rev not in segment_ids:
                        findings.append(
                            f"Right angle constraint '{c.id}' references non-existent arm segment '{arm}'"
                        )

            elif isinstance(c, AngleValueConstraint):
                if (
                    c.value <= 0
                    or c.value >= 360
                    or math.isnan(c.value)
                    or math.isinf(c.value)
                ):
                    findings.append(
                        f"Invalid angle measure in constraint '{c.id}': {c.value}"
                    )

        if candidate_data.domain == "math.geometry2d":
            for u in candidate_data.unknowns:
                if u.quantity == "area":
                    if u.target not in triangle_ids:
                        findings.append(
                            f"Unknown target '{u.target}' quantity invalid: area requires a triangle target"
                        )
                    continue
                if u.quantity != "length":
                    findings.append(
                        f"Unknown target '{u.target}' quantity invalid for V1A Triangle: expected 'length', got '{u.quantity}'"
                    )
                u_rev = u.target[::-1] if len(u.target) == 2 else u.target
                if u.target not in segment_ids and u_rev not in segment_ids:
                    findings.append(
                        f"Unknown target '{u.target}' references non-existent segment"
                    )

        # 4. Check for Answer Leakage in Givens vs Derived Values
        unknown_targets = {u.target for u in candidate_data.unknowns}
        for c in candidate_data.constraints:
            if isinstance(c, LengthConstraint) and (
                c.target in unknown_targets or c.target[::-1] in unknown_targets
            ):
                if c.source == "derived":
                    findings.append(
                        f"Derived solution value for unknown '{c.target}' cannot be included as a given constraint in ProblemData"
                    )

        # 5. Cross-Verification of Geometric Facts against Snapshot Stem
        stem = snapshot.visual_source
        for c in candidate_data.constraints:
            if isinstance(c, LengthConstraint) and c.source == "given":
                target_parts = re.findall(r"[A-Z]p?", c.target)
                if len(target_parts) == 2 and "".join(target_parts) == c.target:
                    display_parts = tuple(
                        part.replace("p", "'") for part in target_parts
                    )
                    target_names = (
                        "".join(display_parts),
                        "".join(reversed(display_parts)),
                    )
                else:
                    target_names = (c.target, c.target[::-1])
                pattern = (
                    r"(?<![A-Za-z0-9])(?:"
                    + "|".join(re.escape(name) for name in target_names)
                    + r")(?![A-Za-z0-9])\s*=\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:(cm|dm|mm|m|km)\b)?"
                )
                match = re.search(pattern, stem.replace("$", "").replace(r"\'", "'"))
                if not match:
                    findings.append(
                        f"Given length constraint '{c.id}' target '{c.target}' is not present in snapshot stem text"
                    )
                else:
                    val_str, unit_str = match.groups()
                    try:
                        val = float(val_str.replace(",", "."))
                    except (ValueError, OverflowError):
                        val = -1.0
                    unit_clean = unit_str.lower().strip() if unit_str else ""
                    if (
                        not math.isclose(val, c.value, rel_tol=1e-4)
                        or unit_clean != c.unit
                    ):
                        findings.append(
                            f"Length constraint '{c.id}' ({c.target} = {c.value} {c.unit}) does not match snapshot stem fact ({val} {unit_clean})"
                        )

            elif isinstance(c, RightAngleConstraint):
                if not re.search(
                    r"vuông\s+(?:tại|ở)\s*" + re.escape(c.vertex), stem, re.IGNORECASE
                ):
                    findings.append(
                        f"Right angle constraint '{c.id}' vertex '{c.vertex}' is not confirmed by snapshot stem text"
                    )

            elif isinstance(c, AngleValueConstraint):
                clean_stem = stem.replace("$", "")
                val_deg = int(c.value) if c.value.is_integer() else c.value
                pattern = (
                    r"(?:\\widehat\{"
                    + re.escape(c.target)
                    + r"\}|\\widehat\s+"
                    + re.escape(c.target)
                    + r"|\\angle\s*"
                    + re.escape(c.target)
                    + r"|góc\s+"
                    + re.escape(c.target)
                    + r")\s*=\s*"
                    + re.escape(str(val_deg))
                )
                if not re.search(pattern, clean_stem, re.IGNORECASE):
                    findings.append(
                        f"Angle constraint '{c.id}' ({c.target} = {c.value}°) is not confirmed by snapshot stem text"
                    )

        if candidate_data.domain == "math.geometry2d":
            stem_clean = stem.replace("$", "")
            for u in candidate_data.unknowns:
                if u.quantity == "area":
                    if not re.search(
                        r"(?:tính|tìm)\s+diện\s+tích\s+(?:tam\s+gi[áa]c\s+)?"
                        + re.escape(u.target)
                        + r"\b",
                        stem_clean,
                        re.IGNORECASE,
                    ):
                        findings.append(
                            f"Unknown area target '{u.target}' is not requested in snapshot stem text"
                        )
                    continue
                u_rev = u.target[::-1] if len(u.target) == 2 else u.target
                pattern = (
                    r"(?:tính|tìm|độ\s+dài)\s*(?:độ\s+dài\s+)?(?:đoạn\s+thẳng\s+|cạnh\s+)?(?:\b"
                    + re.escape(u.target)
                    + r"\b|\b"
                    + re.escape(u_rev)
                    + r"\b)"
                )
                if not re.search(pattern, stem_clean, re.IGNORECASE):
                    findings.append(
                        f"Unknown target '{u.target}' is not requested in snapshot stem text"
                    )

        if findings:
            return ProblemValidationResult(
                is_valid=False,
                validated_data=None,
                findings=tuple(findings),
                error_code="PROBLEM_INVALID",
                detail_code="GEOMETRIC_FACTS_INVALID",
            )

        validated_copy = candidate_data.model_copy(deep=True)
        canonical_hash = compute_canonical_problem_hash(validated_copy)

        return ProblemValidationResult(
            is_valid=True,
            validated_data=validated_copy,
            canonical_hash=canonical_hash,
        )
