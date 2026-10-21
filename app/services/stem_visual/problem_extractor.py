"""Problem Extractor extracting structured candidate ProblemData from FinalQuestionSnapshot."""

from __future__ import annotations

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
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_line_circle_evidence(stem)
        if evidence.match_status == TemplateMatchStatus.UNSUPPORTED:
            evidence = parse_number_line_evidence(stem)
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
        visual_template = None
        linear_region = None
        linear_system: tuple[tuple[float, float, float, str], ...] = ()
        schematic_kind = None
        unit_circle_angle = None
        wheel_data = None
        conic_data = None
        line_circle_data = None
        number_line_data = None
        spatial_relation_data = None
        conic_chord = None
        graph_expression = None
        graph_domain_interval = None
        graph_rational_coefficients = None
        sign_quadratic = None
        sign_graph_requested = False
        sign_number_line_requested = False
        section_data = None
        rational_sign = None
        piecewise_data = None
        transformed_conic = None
        arbitrary_section = None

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
            objects.append(PointObject(id="O"))
            if evidence.kind == "cone":
                objects.append(PointObject(id="S"))
            if evidence.kind in ("circle", "unit_circle"):
                objects.append(PointObject(id="A"))

        elif isinstance(evidence, ParsedSchematicEvidence):
            from app.services.stem_visual.templates.schematic import schematic_geometry

            domain = "math.schematic_geometry"
            visual_template = evidence.template_id
            schematic_kind = evidence.kind
            point_map, edges = schematic_geometry(evidence.kind)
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
            for name, _ in coordinate_points:
                objects.append(PointObject(id=name))
            for start, end in evidence.vectors:
                objects.append(
                    SegmentObject(id=f"{start}{end}", endpoints=(start, end))
                )

        # 2. Solid Geometry Template Extraction
        elif isinstance(evidence, ParsedSolidGeometryEvidence):
            domain = "math.solid_geometry"
            for v in evidence.all_vertices:
                objects.append(PointObject(id=v))
            for edge in evidence.edges:
                seg_id = f"{edge.from_vertex}{edge.to_vertex}"
                objects.append(
                    SegmentObject(
                        id=seg_id, endpoints=(edge.from_vertex, edge.to_vertex)
                    )
                )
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
            visual_template=visual_template,
            linear_region=linear_region,
            linear_system=linear_system,
            schematic_kind=schematic_kind,
            unit_circle_angle=unit_circle_angle,
            wheel_data=wheel_data,
            conic_data=conic_data,
            line_circle_data=line_circle_data,
            number_line_data=number_line_data,
            spatial_relation_data=spatial_relation_data,
            conic_chord=conic_chord,
            graph_expression=graph_expression,
            graph_domain_interval=graph_domain_interval,
            graph_rational_coefficients=graph_rational_coefficients,
            sign_quadratic=sign_quadratic,
            sign_graph_requested=sign_graph_requested,
            sign_number_line_requested=sign_number_line_requested,
            section_data=section_data,
            rational_sign=rational_sign,
            piecewise_data=piecewise_data,
            transformed_conic=transformed_conic,
            arbitrary_section=arbitrary_section,
        )

        return ProblemExtractionResult(
            is_successful=True,
            candidate_data=problem_data,
        )
