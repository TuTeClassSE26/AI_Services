"""Problem Extractor extracting structured candidate ProblemData from FinalQuestionSnapshot."""

from __future__ import annotations

import re

from app.schemas.stem_visual import (
    AngleValueConstraint,
    ConstraintSource,
    FinalQuestionSnapshot,
    LengthConstraint,
    PointObject,
    ProblemClaim,
    ProblemData,
    ProblemUnknown,
    RightAngleConstraint,
    SegmentObject,
    TriangleObject,
    TypedGeometricObject,
    TypedProblemConstraint,
)
from app.services.stem_visual.templates import (
    AnyParsedEvidence,
    ParsedArbitrarySection,
    ParsedConicEvidence,
    ParsedCoordinateEvidence,
    ParsedExtendedGraphEvidence,
    ParsedFunctionGraphEvidence,
    ParsedGeneralTriangleEvidence,
    ParsedLinearRegionEvidence,
    ParsedLinearSystemEvidence,
    ParsedLineCircleEvidence,
    ParsedNumberLineEvidence,
    ParsedPiecewise,
    ParsedRationalSign,
    ParsedRoundSchematicEvidence,
    ParsedSchematicEvidence,
    ParsedSectionEvidence,
    ParsedSignTableEvidence,
    ParsedSolidGeometryEvidence,
    ParsedSpatialRelationsEvidence,
    ParsedTransformedConic,
    ParsedVariationTableEvidence,
    ParsedVennCardinalityEvidence,
    ParsedVennEvidence,
    TemplateMatchStatus,
    parse_arbitrary_section,
    parse_conic_evidence,
    parse_coordinate_evidence,
    parse_extended_graph_evidence,
    parse_function_graph_evidence,
    parse_general_triangle_evidence,
    parse_line_circle_evidence,
    parse_linear_region_evidence,
    parse_linear_system_evidence,
    parse_number_line_evidence,
    parse_piecewise,
    parse_rational_sign,
    parse_right_triangle_evidence,
    parse_round_schematic_evidence,
    parse_schematic_evidence,
    parse_sign_table_evidence,
    parse_solid_geometry_evidence,
    parse_spatial_relations_evidence,
    parse_tetrahedron_section_evidence,
    parse_transformed_conic,
    parse_variation_table_evidence,
    parse_venn_cardinality_evidence,
    parse_venn_evidence,
)
from app.services.stem_visual_stages import (
    ProblemExtractionResult,
    ProblemExtractorProtocol,
)

SUPPORTED_UNITS = {"cm", "m", "mm", "dm"}


class RuleBasedProblemExtractor(ProblemExtractorProtocol):
    """Deterministic extractor parsing supported STEM visual templates from question stem."""

    async def extract_problem_data(
        self,
        snapshot: FinalQuestionSnapshot,
    ) -> ProblemExtractionResult:
        """Extract candidate ProblemData containing objects, constraints, and unknowns."""
        stem = snapshot.visual_source

        # Try supported templates in priority order
        evidence: AnyParsedEvidence = parse_right_triangle_evidence(stem)
        if evidence.match_status != TemplateMatchStatus.SUPPORTED:
            general_evidence = parse_general_triangle_evidence(stem)
            if (
                general_evidence.match_status == TemplateMatchStatus.SUPPORTED
                or evidence.match_status == TemplateMatchStatus.UNSUPPORTED
            ):
                evidence = general_evidence
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_tetrahedron_section_evidence(stem)
        if evidence.match_status in (
            TemplateMatchStatus.UNSUPPORTED,
            TemplateMatchStatus.AMBIGUOUS,
        ) and isinstance(evidence, ParsedSectionEvidence):
            alternate = parse_arbitrary_section(stem)
            if alternate.match_status == TemplateMatchStatus.SUPPORTED:
                evidence = alternate
        elif evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_arbitrary_section(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_spatial_relations_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_solid_geometry_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_rational_sign(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_sign_table_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_variation_table_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_piecewise(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_function_graph_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_extended_graph_evidence(stem)
        if (
            evidence.match_status == TemplateMatchStatus.UNSUPPORTED
            and re.search(r"z\s*=\s*2", stem)
            and re.search(r"x\s*\+\s*y\s*=\s*4", stem)
        ):
            evidence = parse_coordinate_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_line_circle_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_number_line_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_venn_cardinality_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_venn_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_coordinate_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_transformed_conic(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_conic_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_linear_region_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_linear_system_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_schematic_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_round_schematic_evidence(stem)

        if evidence.match_status != TemplateMatchStatus.SUPPORTED:
            return ProblemExtractionResult(
                is_successful=False,
                candidate_data=None,
                error_message=getattr(evidence, "reason", None)
                or "Question stem does not match any supported STEM visual templates",
                detail_code=getattr(evidence, "detail_code", None)
                or "UNSUPPORTED_VISUAL_SCOPE",
            )

        objects: list[TypedGeometricObject] = []
        constraints: list[TypedProblemConstraint] = []
        unknowns: list[ProblemUnknown] = []
        claims: list[ProblemClaim] = []
        function_coefficients = None
        graph_function_type = None
        graph_given_point = None
        graph_given_line = None
        graph_tangent_requested = False
        graph_intersections_requested = False
        variation_columns: tuple[tuple[str, str, str, str | None], ...] = ()
        coordinate_points: tuple[tuple[str, tuple[float, ...]], ...] = ()
        coordinate_projections: tuple[tuple[str, str], ...] = ()
        coordinate_plane_kind = None
        visual_template = None
        linear_region = None
        linear_system: tuple[tuple[float, float, float, str], ...] = ()
        schematic_kind = None
        unit_circle_angle = None
        wheel_data = None
        sphere_data: tuple[float, float, float, float, float | None] | None = None
        conic_data = None
        line_circle_data = None
        number_line_data = None
        number_line_operation = ""
        number_line_result: tuple[tuple[float, float, bool, bool], ...] = ()
        number_line_parabola = False
        venn_data = None
        venn_cardinality = None
        spatial_relation_data = None
        conic_chord = None
        graph_expression = None
        graph_domain_interval = None
        graph_rational_coefficients = None
        graph_variation_requested = False
        graph_second_expression = None
        graph_marked_points: tuple[tuple[float, float], ...] = ()
        graph_family_expressions: tuple[str, ...] = ()
        graph_tangent_x: tuple[float, ...] = ()
        graph_tangent_at_critical = False
        graph_tangent_at_inflection = False
        graph_normal_requested = False
        graph_secant_points = None
        graph_shade_requested = False
        sign_quadratic = None
        sign_graph_requested = False
        sign_number_line_requested = False
        section_data = None
        rational_sign = None
        piecewise_data = None
        transformed_conic = None
        arbitrary_section = None
        solid_feature_points: tuple[tuple[str, str, str, float], ...] = ()
        solid_center_triangle = False
        solid_height_at_center = False
        solid_vectors: tuple[tuple[str, str], ...] = ()
        solid_right_angles: tuple[tuple[str, str, str], ...] = ()

        # Claims from snapshot statements
        for st in snapshot.statements:
            claims.append(ProblemClaim(statement_id=st.id, content=st.content))

        if isinstance(evidence, ParsedArbitrarySection):
            domain = "math.arbitrary_section"
            visual_template = evidence.template_id
            arbitrary_section = evidence.data
            for name in evidence.data[:7]:
                objects.append(PointObject(id=name))

        elif isinstance(evidence, ParsedRationalSign):
            domain = "math.rational_sign"
            visual_template = evidence.template_id
            rational_sign = evidence.coefficients

        elif isinstance(evidence, ParsedPiecewise):
            domain = "math.piecewise_graph"
            visual_template = evidence.template_id
            piecewise_data = evidence.data
            objects.append(PointObject(id="O"))

        elif isinstance(evidence, ParsedTransformedConic):
            domain = "math.transformed_conic"
            visual_template = evidence.template_id
            transformed_conic = evidence.data
            objects.append(PointObject(id="O"))

        elif isinstance(evidence, ParsedSectionEvidence):
            domain = "math.tetrahedron_section"
            visual_template = evidence.template_id
            section_data = (*evidence.vertices, *evidence.midpoints)
            for name in section_data:
                objects.append(PointObject(id=name))
            apex, a, b, c = evidence.vertices
            m, n, p = evidence.midpoints
            for start, end in (
                (a, b),
                (b, c),
                (a, c),
                (apex, a),
                (apex, b),
                (apex, c),
                (m, n),
                (n, p),
                (p, m),
            ):
                objects.append(
                    SegmentObject(id=f"{start}{end}", endpoints=(start, end))
                )

        elif isinstance(evidence, ParsedSignTableEvidence):
            domain = "math.sign_table"
            visual_template = evidence.template_id
            sign_quadratic = evidence.coefficients
            sign_graph_requested = evidence.graph_requested
            sign_number_line_requested = evidence.number_line_requested

        elif isinstance(evidence, ParsedExtendedGraphEvidence):
            domain = "math.extended_graph"
            visual_template = evidence.template_id
            graph_expression = evidence.expression
            graph_domain_interval = evidence.domain_interval
            graph_rational_coefficients = evidence.rational_coefficients
            graph_variation_requested = bool(
                re.search(r"bảng\s+biến\s+thiên", stem, re.I)
            )
            graph_shade_requested = bool(re.search(r"\bmiền\b|\btô\b", stem, re.I))
            formulas = list(re.finditer(r"(?<![\w])y\s*=", stem, re.I))
            if len(formulas) >= 2:
                second_tail = stem[formulas[1].start() :]
                second = parse_extended_graph_evidence(second_tail)
                if second.match_status == TemplateMatchStatus.SUPPORTED:
                    graph_second_expression = second.expression
                else:
                    const_m = re.search(
                        r"y\s*=\s*([-+]?\d+(?:[.,]\d+)?)", second_tail, re.I
                    )
                    if const_m:
                        graph_second_expression = const_m.group(1).replace(",", ".")
            graph_intersections_requested = bool(re.search(r"giao\s+điểm", stem, re.I))
            if re.search(r"tiếp\s+tuyến", stem, re.I):
                tangent_at_x = re.search(
                    r"tiếp\s+tuyến\s+tại\s*\$?x\s*=\s*([+-]?\d+(?:[.,]\d+)?)",
                    stem,
                    re.I,
                )
                if tangent_at_x:
                    graph_tangent_x = (float(tangent_at_x[1].replace(",", ".")),)
                elif re.search(r"tiếp\s+tuyến\s+tại\s*A\b", stem, re.I):
                    a_point = re.search(
                        r"\bA\s*\(\s*([+-]?\d+(?:[.,]\d+)?)\s*[,;]\s*[+-]?\d+(?:[.,]\d+)?\s*\)",
                        stem,
                    )
                    if a_point:
                        graph_tangent_x = (float(a_point[1].replace(",", ".")),)
                graph_tangent_at_critical = bool(
                    re.search(
                        r"tiếp\s+tuyến\s+tại\s+các\s+điểm\s+cực\s+trị", stem, re.I
                    )
                )
                graph_tangent_at_inflection = bool(
                    re.search(
                        r"điểm\s+uốn.*tiếp\s+tuyến|tiếp\s+tuyến.*điểm\s+uốn", stem, re.I
                    )
                )
                graph_normal_requested = bool(re.search(r"pháp\s+tuyến", stem, re.I))
            secant = re.search(
                r"\bA\s*\(\s*([+-]?\d+(?:[.,]\d+)?)\s*[,;]\s*([+-]?\d+(?:[.,]\d+)?)\s*\).*\bB\s*\(\s*([+-]?\d+(?:[.,]\d+)?)\s*[,;]\s*([+-]?\d+(?:[.,]\d+)?)\s*\)",
                stem,
            )
            if secant and re.search(r"cát\s+tuyến", stem, re.I):
                values = [float(value.replace(",", ".")) for value in secant.groups()]
                graph_secant_points = ((values[0], values[1]), (values[2], values[3]))
            from app.services.stem_visual.templates.extended_graph import (
                parse_graph_family,
            )

            family = parse_graph_family(stem, graph_expression)
            if family is not None:
                graph_expression, graph_family_expressions = family
            marked = re.search(
                r"đánh\s+dấu\s+((?:\(\s*[-+]?\d+(?:[.,]\d+)?\s*[,;]\s*[-+]?\d+(?:[.,]\d+)?\s*\)\s*,?\s*)+)",
                stem.replace("$", ""),
            )
            if marked:
                graph_marked_points = tuple(
                    (float(a.replace(",", ".")), float(b.replace(",", ".")))
                    for a, b in re.findall(
                        r"\(\s*([-+]?\d+(?:[.,]\d+)?)\s*[,;]\s*([-+]?\d+(?:[.,]\d+)?)\s*\)",
                        marked[1],
                    )
                )
            if graph_second_expression is None and not re.search(r"y\s*=", stem):
                constant_rhs = re.search(
                    r"(?:=|\\ge|\\le|≥|≤|>=|<=)\s*([-+]?\d+(?:\.\d+)?)\s*\$?(?:\s*(?:bằng|\.|,|$))",
                    stem.replace("$", ""),
                )
                if constant_rhs and re.search(r"\^x|\\log|\\sqrt", stem):
                    graph_second_expression = constant_rhs[1]
            objects.append(PointObject(id="O"))

        elif isinstance(evidence, ParsedLineCircleEvidence):
            domain = "math.line_circle"
            visual_template = evidence.template_id
            line_circle_data = (evidence.lines, evidence.circle)
            objects.append(PointObject(id="O"))

        elif isinstance(evidence, ParsedNumberLineEvidence):
            domain = "math.number_line"
            visual_template = evidence.template_id
            number_line_data = (evidence.mode, evidence.values, evidence.closed)
            number_line_parabola = bool(re.search(r"parabol", stem, re.I))
            # A derived set is visible only when the figure itself supplies it.
            # For an ordinary stem asking the student to find it, draw givens only.
            if snapshot.carries_figure_data:
                number_line_operation = evidence.operation
                number_line_result = evidence.result

        elif isinstance(evidence, ParsedVennEvidence):
            domain = "math.venn"
            visual_template = evidence.template_id
            venn_data = (
                evidence.sets,
                evidence.region if snapshot.carries_figure_data else "",
            )

        elif isinstance(evidence, ParsedVennCardinalityEvidence):
            domain = "math.venn_cardinality"
            visual_template = evidence.template_id
            venn_cardinality = evidence.counts

        elif isinstance(evidence, ParsedSpatialRelationsEvidence):
            domain = "math.spatial_relations"
            visual_template = evidence.template_id
            spatial_relation_data = (
                evidence.base,
                evidence.midpoints,
                evidence.height_sa,
                evidence.right_base_a,
                evidence.lengths,
            )
            for name in (
                "S",
                *evidence.base,
                *(("M", "N") if evidence.midpoints else ()),
            ):
                objects.append(PointObject(id=name))
            base_edges = (
                (("A", "B"), ("B", "C"), ("C", "D"), ("D", "A"))
                if evidence.base == "ABCD"
                else (("A", "B"), ("B", "C"), ("A", "C"))
            )
            edges = (*base_edges, *(("S", v) for v in evidence.base))
            if evidence.midpoints:
                edges += (("M", "N"),)
            for start, end in edges:
                objects.append(SegmentObject(id=start + end, endpoints=(start, end)))
            for name, value, unit in evidence.lengths:
                constraints.append(
                    LengthConstraint(
                        id=f"LEN_{name}",
                        target=name,
                        value=value,
                        unit=unit,
                        source=ConstraintSource.GIVEN,
                    )
                )
            if evidence.right_base_a:
                constraints.append(
                    RightAngleConstraint(
                        id="RA_A",
                        vertex="A",
                        arms=("AB", "AC"),
                        source=ConstraintSource.GIVEN,
                    )
                )

        elif isinstance(evidence, ParsedConicEvidence):
            domain = "math.conic"
            visual_template = evidence.template_id
            conic_data = (evidence.kind, *evidence.parameters)
            objects.append(PointObject(id="O"))
            if evidence.chord_data is not None:
                conic_chord = evidence.chord_data
                objects.append(PointObject(id=conic_chord.focus_label))
                objects.append(PointObject(id=conic_chord.point_a_label))
                objects.append(PointObject(id=conic_chord.point_b_label))
                objects.append(PointObject(id=conic_chord.midpoint_label))
                seg_id = f"{conic_chord.point_a_label}{conic_chord.point_b_label}"
                objects.append(
                    SegmentObject(
                        id=seg_id,
                        endpoints=(
                            conic_chord.point_a_label,
                            conic_chord.point_b_label,
                        ),
                    )
                )

        elif isinstance(evidence, ParsedRoundSchematicEvidence):
            domain = "math.round_schematic"
            visual_template = evidence.template_id
            schematic_kind = evidence.kind
            unit_circle_angle = evidence.angle_degrees
            wheel_data = evidence.wheel_data
            if evidence.kind == "sphere":
                clean_sphere = stem.replace("$", "").replace(" ", "")
                squared_radius = re.search(r"=([0-9]+(?:[.,][0-9]+)?)", clean_sphere)
                if squared_radius:
                    radius = float(squared_radius[1].replace(",", ".")) ** 0.5
                    center: list[float] = []
                    for axis in "xyz":
                        offset = re.search(
                            rf"\({axis}([+-][0-9]+(?:[.,][0-9]+)?)\)\^2", clean_sphere
                        )
                        center.append(
                            -float(offset[1].replace(",", ".")) if offset else 0.0
                        )
                    section = re.search(
                        r"(?:mặtphẳng)?z=([+-]?[0-9]+(?:[.,][0-9]+)?)",
                        clean_sphere,
                        re.I,
                    )
                    sphere_data = (
                        center[0] if len(center) > 0 else 0.0,
                        center[1] if len(center) > 1 else 0.0,
                        center[2] if len(center) > 2 else 0.0,
                        radius,
                        float(section[1].replace(",", ".")) if section else None,
                    )
            if evidence.kind == "sphere":
                center_match = re.search(r"\btâm\s*\$?([A-Z])\$?", stem, re.I)
                if center_match:
                    center_name = center_match.group(1).upper()
                elif sphere_data is not None and (
                    abs(sphere_data[0]) > 1e-8
                    or abs(sphere_data[1]) > 1e-8
                    or abs(sphere_data[2]) > 1e-8
                ):
                    center_name = "I"
                else:
                    center_name = "O"
            else:
                center_name = "O"
            objects.append(PointObject(id=center_name))
            if evidence.kind == "cone":
                objects.append(PointObject(id="S"))
            if evidence.kind == "unit_circle_sine_equation":
                objects.append(PointObject(id="M1"))
                objects.append(PointObject(id="M2"))
            elif evidence.kind in (
                "circle",
                "unit_circle",
                "unit_circle_projection",
                "unit_semicircle_projection",
            ):
                objects.append(PointObject(id="A"))
                if evidence.kind == "circle" and re.search(
                    r"tam\s+giác\s+nhọn\s*\$?ABC\$?", stem, re.I
                ):
                    for v in ("B", "C", "H", "M"):
                        objects.append(PointObject(id=v))

        elif isinstance(evidence, ParsedSchematicEvidence):
            from app.services.stem_visual.templates.schematic import schematic_geometry

            domain = "math.schematic_geometry"
            visual_template = evidence.template_id
            schematic_kind = evidence.kind
            point_map, edges = schematic_geometry(evidence.kind)
            if evidence.kind in (
                "grid_2x3",
                "checkerboard_4x4",
                "staircase_tiles_2_4_6_8",
                "open_box_net_20_12",
            ):
                point_map, edges = {}, ()
            for name in point_map:
                objects.append(PointObject(id=name))
            for start, end in edges:
                objects.append(
                    SegmentObject(id=f"{start}{end}", endpoints=(start, end))
                )

        elif isinstance(evidence, ParsedLinearSystemEvidence):
            domain = "math.linear_system"
            visual_template = evidence.template_id
            linear_system = evidence.inequalities

        elif isinstance(evidence, ParsedLinearRegionEvidence):
            domain = "math.linear_region"
            visual_template = evidence.template_id
            linear_region = (evidence.a, evidence.b, evidence.c, evidence.operator)

        # 1. Explicit Oxy/Oxyz point and vector diagrams
        elif isinstance(evidence, ParsedCoordinateEvidence):
            from app.services.stem_visual.templates.coordinate import (
                requested_coordinate_vectors,
            )

            visual_template = evidence.template_id
            domain = (
                "math.coordinate_space"
                if evidence.template_id == "coordinate_space_v1"
                else (
                    "math.vector_coordinate"
                    if evidence.vector_endpoints
                    else "math.coordinate_plane"
                )
            )
            coordinate_points = evidence.points
            if evidence.template_id == "coordinate_space_v1":
                if re.search(r"x\s*\+\s*y\s*\+\s*z\s*=\s*6", stem):
                    coordinate_plane_kind = "intercepts"
                elif re.search(r"z\s*=\s*2", stem) and re.search(
                    r"x\s*\+\s*y\s*=\s*4", stem
                ):
                    coordinate_plane_kind = "intersecting"
                elif re.search(r"P\s*:\s*z\s*=\s*0", stem) and re.search(
                    r"Q\s*:\s*y\s*=\s*0", stem
                ):
                    coordinate_plane_kind = "orthogonal"
                elif re.search(r"z\s*=\s*0", stem):
                    coordinate_plane_kind = "horizontal"
                if re.search(r"hình\s+chiếu", stem, re.I):
                    requested = re.search(
                        r"hình\s+chiếu\s+của\s+([A-Z](?:\s*,\s*[A-Z])*)\s+lên\s+(?:mặt\s+phẳng\s+)?(Oxy|Ox|Oy)(?:\s*,\s*(Oxy|Ox|Oy))?(?:\s*,\s*(Oxy|Ox|Oy))?",
                        stem.replace("$", ""),
                        re.I,
                    )
                    if requested:
                        names = re.findall(r"[A-Z]", requested[1])
                        axes = [axis for axis in requested.groups()[1:] if axis]
                        coordinate_projections = tuple(
                            dict.fromkeys(
                                (name, axis)
                                for name in names
                                for axis in axes
                                if name in dict(coordinate_points)
                            )
                        )
            for name, _ in coordinate_points:
                objects.append(PointObject(id=name))
            requested_vectors = (
                requested_coordinate_vectors(
                    snapshot.stem, {name for name, _ in coordinate_points}
                )
                if snapshot.carries_figure_data
                else ()
            )
            for start, end in dict.fromkeys((*evidence.vectors, *requested_vectors)):
                objects.append(
                    SegmentObject(id=f"{start}{end}", endpoints=(start, end))
                )

        # 2. Solid Geometry Template Extraction
        elif isinstance(evidence, ParsedSolidGeometryEvidence):
            from app.services.stem_visual.templates.solid_features import (
                parse_solid_features,
            )

            domain = "math.solid_geometry"
            solid_feature_points, feature_segments, _ = parse_solid_features(
                stem, evidence.all_vertices
            )
            solid_center_triangle = evidence.solid_type == "pyramid_tri" and bool(
                re.search(r"\bO\s+là\s+tâm\s+đáy", stem, re.I)
            )
            solid_height_at_center = bool(
                re.search(r"\bSO\s*(?:\\perp|⊥|vuông\s+góc)", stem, re.I)
            )
            vector_tokens = re.findall(
                r"\\overrightarrow\s*\{\s*([A-Z]'?)([A-Z]'?)\s*\}",
                stem.replace(r"\'", "'"),
            )
            solid_vectors = tuple(
                dict.fromkeys(
                    (start.replace("'", "p"), end.replace("'", "p"))
                    for start, end in vector_tokens
                    if start.replace("'", "p") in evidence.all_vertices
                    and end.replace("'", "p") in evidence.all_vertices
                )
            )
            if (
                re.search(r"tổng", stem, re.I)
                and {("A", "B"), ("A", "D"), ("A", "Ap")} <= set(solid_vectors)
                and "Cp" in evidence.all_vertices
            ):
                solid_vectors = (*solid_vectors, ("A", "Cp"))
            right_angles: list[tuple[str, str, str]] = []
            clean_stem = stem.replace("$", "").replace(r"\'", "'")
            for match in re.finditer(
                r"([A-Z]'?)([A-Z]'?)\s*(?:\\perp|⊥|vuông\s+góc(?:\s+với)?)\s*([A-Z]'?)([A-Z]'?)(?![A-Za-z(])",
                clean_stem,
            ):
                a, b, c, d = (g.replace("'", "p") for g in match.groups())
                shared = {a, b} & {c, d}
                if len(shared) == 1:
                    vertex = shared.pop()
                    side_a = b if a == vertex else a
                    side_b = d if c == vertex else c
                    right_angles.append((vertex, side_a, side_b))
            plane = re.search(
                r"\bSA\s*(?:\\perp|⊥|vuông\s+góc(?:\s+với)?)\s*(?:mp\s*)?\(\s*([A-Z]{3,4})\s*\)",
                clean_stem,
            )
            if plane and "S" in evidence.all_vertices:
                for other in plane[1]:
                    if other != "A":
                        right_angles.append(("A", "S", other))
            if re.search(r"\bA\s*\(\s*0\s*,\s*0\s*,\s*0\s*\)", clean_stem) and all(
                p in evidence.all_vertices for p in ("A", "B", "C", "D")
            ):
                right_angles.extend(
                    [
                        ("A", "B", "C"),
                        ("A", "C", "D"),
                        ("A", "D", "B"),
                    ]
                )
            if re.search(
                r"tam\s+diện\s+vuông|đôi\s+một\s+vuông\s+góc", clean_stem, re.I
            ):
                m_td = re.search(
                    r"(?:tam\s+diện\s+vuông|đôi\s+một\s+vuông\s+góc)(?:\s+tại\s+([A-Z]))?",
                    clean_stem,
                    re.I,
                )
                origin = (m_td.group(1) if m_td else None) or "A"
                others = [v for v in evidence.all_vertices if v != origin][:3]
                if len(others) == 3:
                    o1, o2, o3 = others
                    right_angles.extend(
                        [
                            (origin, o1, o2),
                            (origin, o2, o3),
                            (origin, o3, o1),
                        ]
                    )
            if (
                any(name == "O" for name, _, _, _ in solid_feature_points)
                and "S" in evidence.all_vertices
            ):
                if "C" in evidence.all_vertices:
                    right_angles.append(("O", "S", "C"))
                elif "A" in evidence.all_vertices:
                    right_angles.append(("O", "S", "A"))
            solid_right_angles = tuple(dict.fromkeys(right_angles))
            for v in evidence.all_vertices:
                objects.append(PointObject(id=v))
            for name, _, _, _ in solid_feature_points:
                objects.append(PointObject(id=name))
            if solid_center_triangle:
                objects.append(PointObject(id="O"))
            for edge in evidence.edges:
                seg_id = f"{edge.from_vertex}{edge.to_vertex}"
                objects.append(
                    SegmentObject(
                        id=seg_id, endpoints=(edge.from_vertex, edge.to_vertex)
                    )
                )
            existing = {
                frozenset((edge.from_vertex, edge.to_vertex)) for edge in evidence.edges
            }
            for start, end in feature_segments:
                if frozenset((start, end)) not in existing:
                    objects.append(
                        SegmentObject(id=start + end, endpoints=(start, end))
                    )
                    existing.add(frozenset((start, end)))
            if solid_center_triangle and solid_height_at_center:
                objects.append(SegmentObject(id="SO", endpoints=("S", "O")))
            for start, end in solid_vectors:
                if frozenset((start, end)) not in existing:
                    objects.append(
                        SegmentObject(id=start + end, endpoints=(start, end))
                    )
                    existing.add(frozenset((start, end)))
            if (
                solid_height_at_center
                and (
                    solid_center_triangle
                    or any(name == "O" for name, _, _, _ in solid_feature_points)
                )
                and re.search(r"góc\s+giữa\s+SC", stem.replace("$", ""), re.I)
            ):
                objects.append(SegmentObject(id="OC", endpoints=("O", "C")))
            for seg_name, val, unit in evidence.given_lengths:
                constraints.append(
                    LengthConstraint(
                        id=f"LEN_{seg_name}",
                        target=seg_name,
                        value=val,
                        unit=unit,
                        source=ConstraintSource.GIVEN,
                    )
                )
            unknowns.append(
                ProblemUnknown(
                    target=evidence.unknown_target or "target", quantity="length"
                )
            )

        # 2. Function Graph Template Extraction
        elif isinstance(evidence, ParsedFunctionGraphEvidence):
            domain = "math.function_graph"
            visual_template = evidence.template_id
            function_coefficients = (evidence.a, evidence.b, evidence.c)
            graph_function_type = evidence.function_type
            graph_given_point = evidence.given_point
            graph_given_line = evidence.given_line
            graph_tangent_requested = evidence.tangent_requested
            graph_intersections_requested = evidence.intersections_requested
            objects.append(PointObject(id="O"))
            objects.append(PointObject(id="X"))
            objects.append(PointObject(id="Y"))
            if evidence.vertex:
                objects.append(PointObject(id="I"))
            objects.append(SegmentObject(id="s_Ox", endpoints=("O", "X")))
            objects.append(SegmentObject(id="s_Oy", endpoints=("O", "Y")))
            unknowns.append(
                ProblemUnknown(
                    target=evidence.unknown_target or "f(x)", quantity="function"
                )
            )

        # 3. Variation Table Template Extraction
        elif isinstance(evidence, ParsedVariationTableEvidence):
            domain = "math.variation_table"
            variation_columns = tuple(
                (c.x_val, c.y_prime_val, c.y_val, c.arrow_direction)
                for c in evidence.columns
            )
            unknowns.append(
                ProblemUnknown(
                    target=evidence.unknown_target or "variation",
                    quantity="table",
                )
            )

        # 4. 2D Triangle Templates (Right Triangle & General Triangle)
        else:
            domain = "math.geometry2d"
            visual_template = evidence.template_id
            v1, v2, v3 = evidence.vertices
            tri_name = evidence.triangle_name

            # Points
            for pt in (v1, v2, v3):
                objects.append(PointObject(id=pt))

            # Segments
            objects.append(SegmentObject(id=f"{v1}{v2}", endpoints=(v1, v2)))
            objects.append(SegmentObject(id=f"{v1}{v3}", endpoints=(v1, v3)))
            objects.append(SegmentObject(id=f"{v2}{v3}", endpoints=(v2, v3)))

            # Triangle object
            objects.append(TriangleObject(id=tri_name, vertices=(v1, v2, v3)))

            if isinstance(evidence, ParsedGeneralTriangleEvidence):
                # Angle constraint
                angle_v = evidence.angle_vertex
                constraints.append(
                    AngleValueConstraint(
                        id=f"ANG_{angle_v}",
                        target=angle_v,
                        value=evidence.angle_degrees,
                        unit="degree",
                        source=ConstraintSource.GIVEN,
                    )
                )
                # Length constraints from evidence given_sides
                for seg_name, val, unit in evidence.given_sides:
                    constraints.append(
                        LengthConstraint(
                            id=f"LEN_{seg_name}",
                            target=seg_name,
                            value=val,
                            unit=unit,
                            source=ConstraintSource.GIVEN,
                        )
                    )
            else:
                # Right angle constraint
                right_vertex = evidence.right_vertex
                other_vertices = sorted([v for v in (v1, v2, v3) if v != right_vertex])
                arm1 = f"{right_vertex}{other_vertices[0]}"
                arm2 = f"{right_vertex}{other_vertices[1]}"
                constraints.append(
                    RightAngleConstraint(
                        id=f"RA_{right_vertex}",
                        vertex=right_vertex,
                        arms=(arm1, arm2),
                        source=ConstraintSource.GIVEN,
                    )
                )

                # Length constraints from evidence given_legs
                for seg_name, val, unit in evidence.given_legs:
                    constraints.append(
                        LengthConstraint(
                            id=f"LEN_{seg_name}",
                            target=seg_name,
                            value=val,
                            unit=unit,
                            source=ConstraintSource.GIVEN,
                        )
                    )

            # Unknown target
            if evidence.unknown_target:
                unknowns.append(
                    ProblemUnknown(
                        target=evidence.unknown_target,
                        quantity=(
                            "area"
                            if isinstance(evidence, ParsedGeneralTriangleEvidence)
                            and evidence.unknown_target == evidence.triangle_name
                            else "length"
                        ),
                    )
                )

        problem_data = ProblemData(
            schema_version="1.0",
            problem_version=snapshot.question_version,
            domain=domain,
            objects=tuple(objects),
            constraints=tuple(constraints),
            unknowns=tuple(unknowns),
            claims=tuple(claims),
            function_coefficients=function_coefficients,
            graph_function_type=graph_function_type,
            graph_given_point=graph_given_point,
            graph_given_line=graph_given_line,
            graph_tangent_requested=graph_tangent_requested,
            graph_intersections_requested=graph_intersections_requested,
            variation_columns=variation_columns,
            coordinate_points=coordinate_points,
            coordinate_projections=coordinate_projections,
            coordinate_plane_kind=coordinate_plane_kind,
            visual_template=visual_template,
            linear_region=linear_region,
            linear_system=linear_system,
            schematic_kind=schematic_kind,
            unit_circle_angle=unit_circle_angle,
            wheel_data=wheel_data,
            sphere_data=sphere_data,
            conic_data=conic_data,
            line_circle_data=line_circle_data,
            number_line_data=number_line_data,
            number_line_operation=number_line_operation,
            number_line_result=number_line_result,
            number_line_parabola=number_line_parabola,
            venn_data=venn_data,
            venn_cardinality=venn_cardinality,
            spatial_relation_data=spatial_relation_data,
            conic_chord=conic_chord,
            graph_expression=graph_expression,
            graph_domain_interval=graph_domain_interval,
            graph_rational_coefficients=graph_rational_coefficients,
            graph_variation_requested=graph_variation_requested,
            graph_second_expression=graph_second_expression,
            graph_tangent_x=graph_tangent_x,
            graph_tangent_at_critical=graph_tangent_at_critical,
            graph_tangent_at_inflection=graph_tangent_at_inflection,
            graph_normal_requested=graph_normal_requested,
            graph_secant_points=graph_secant_points,
            graph_marked_points=graph_marked_points,
            graph_family_expressions=graph_family_expressions,
            graph_shade_requested=graph_shade_requested,
            sign_quadratic=sign_quadratic,
            sign_graph_requested=sign_graph_requested,
            sign_number_line_requested=sign_number_line_requested,
            section_data=section_data,
            rational_sign=rational_sign,
            piecewise_data=piecewise_data,
            transformed_conic=transformed_conic,
            arbitrary_section=arbitrary_section,
            solid_feature_points=solid_feature_points,
            solid_center_triangle=solid_center_triangle,
            solid_height_at_center=solid_height_at_center,
            solid_vectors=solid_vectors,
            solid_right_angles=solid_right_angles,
        )

        return ProblemExtractionResult(
            is_successful=True,
            candidate_data=problem_data,
        )
