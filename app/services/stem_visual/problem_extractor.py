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
from app.services.stem_visual.template_router import match_snapshot
from app.services.stem_visual.templates import (
    AnyParsedEvidence,
    ParsedArbitrarySection,
    ParsedConicEvidence,
    ParsedExtendedGraphEvidence,
    ParsedFigureIREvidence,
    ParsedFunctionGraphEvidence,
    ParsedGeneralTriangleEvidence,
    ParsedLinearRegionEvidence,
    ParsedLinearSystemEvidence,
    ParsedLineCircleEvidence,
    ParsedNumberLineEvidence,
    ParsedPiecewise,
    ParsedPlaneConstructionEvidence,
    ParsedRationalSign,
    ParsedRoundSchematicEvidence,
    ParsedSchematicEvidence,
    ParsedSignTableEvidence,
    ParsedTransformedConic,
    ParsedVariationTableEvidence,
    ParsedVennCardinalityEvidence,
    ParsedVennEvidence,
    TemplateMatchStatus,
    parse_extended_graph_evidence,
)
from app.services.stem_visual_stages import (
    ProblemExtractionResult,
    ProblemExtractorProtocol,
)

SUPPORTED_UNITS = {"cm", "m", "mm", "dm"}


def _stated_length(source: str, segment: str, value: float, unit: str) -> bool:
    """Mirror the G3 validator: the length must be written as 'AB = 5 cm'."""
    names = (segment, segment[::-1])
    match = re.search(
        r"(?<![A-Za-z0-9])(?:"
        + "|".join(re.escape(name) for name in names)
        + r")(?![A-Za-z0-9])\s*=\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:(cm|dm|mm|m|km)\b)?",
        source,
    )
    if not match:
        return False
    try:
        stated = float(match.group(1).replace(",", "."))
    except ValueError:
        return False
    return abs(stated - value) < 1e-6 and (match.group(2) or "").lower() == unit


def _stated_angle(source: str, target: str, degrees: float) -> bool:
    """Mirror the G3 validator: the angle must be written as 'góc AOB = 60'."""
    shown = int(degrees) if float(degrees).is_integer() else degrees
    pattern = (
        r"(?:\\widehat\{"
        + re.escape(target)
        + r"\}|\\widehat\s+"
        + re.escape(target)
        + r"|\\angle\s*"
        + re.escape(target)
        + r"|góc\s+"
        + re.escape(target)
        + r")\s*=\s*"
        + re.escape(str(shown))
    )
    return bool(re.search(pattern, source, re.IGNORECASE))


class RuleBasedProblemExtractor(ProblemExtractorProtocol):
    """Deterministic extractor parsing supported STEM visual templates from question stem."""

    async def extract_problem_data(
        self,
        snapshot: FinalQuestionSnapshot,
    ) -> ProblemExtractionResult:
        """Extract candidate ProblemData containing objects, constraints, and unknowns."""
        match = match_snapshot(snapshot)
        evidence: AnyParsedEvidence = match.evidence
        stem = match.text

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
        visual_template = None
        linear_region = None
        linear_system: tuple[tuple[float, float, float, str], ...] = ()
        schematic_kind = None
        figure_ir: str | None = None
        unit_circle_angle = None
        wheel_data = None
        sphere_data: tuple[float, float, float, float, float | None] | None = None
        conic_data = None
        line_circle_data = None
        plane_construction = None
        plane_claims: tuple[str, ...] = ()
        number_line_data = None
        number_line_operation = ""
        number_line_result: tuple[tuple[float, float, bool, bool], ...] = ()
        number_line_parabola = False
        venn_data = None
        venn_cardinality = None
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

        elif isinstance(evidence, ParsedPlaneConstructionEvidence):
            domain = "math.plane_construction"
            visual_template = evidence.template_id
            plane_construction = evidence.statements
            from app.services.stem_visual.templates.plane_construction import (
                proved_right_angles,
            )

            plane_claims = proved_right_angles(snapshot.stem)
            for name in evidence.point_names:
                objects.append(PointObject(id=name))
            raw_source = stem.replace("$", "").replace(r"\'", "'")
            for seg_name, value, unit in evidence.given_lengths:
                if _stated_length(raw_source, seg_name, value, unit):
                    objects.append(
                        SegmentObject(id=seg_name, endpoints=(seg_name[0], seg_name[1]))
                    )
                    constraints.append(
                        LengthConstraint(
                            id=f"LEN_{seg_name}",
                            target=seg_name,
                            value=value,
                            unit=unit,
                            source=ConstraintSource.GIVEN,
                        )
                    )
            for target, degrees in evidence.given_angles:
                if 0 < degrees < 360 and _stated_angle(raw_source, target, degrees):
                    constraints.append(
                        AngleValueConstraint(
                            id=f"ANG_{target}",
                            target=target,
                            value=degrees,
                            unit="degree",
                            source=ConstraintSource.GIVEN,
                        )
                    )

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

        elif isinstance(evidence, ParsedFigureIREvidence):
            domain = "math.figure_ir"
            visual_template = evidence.template_id
            schematic_kind = evidence.kind
            figure_ir = evidence.ir_json
            for name in evidence.points:
                objects.append(PointObject(id=name.replace("'", "p")))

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
            visual_template=visual_template,
            linear_region=linear_region,
            linear_system=linear_system,
            schematic_kind=schematic_kind,
            figure_ir=figure_ir,
            unit_circle_angle=unit_circle_angle,
            wheel_data=wheel_data,
            sphere_data=sphere_data,
            conic_data=conic_data,
            line_circle_data=line_circle_data,
            plane_construction=plane_construction,
            plane_claims=plane_claims,
            number_line_data=number_line_data,
            number_line_operation=number_line_operation,
            number_line_result=number_line_result,
            number_line_parabola=number_line_parabola,
            venn_data=venn_data,
            venn_cardinality=venn_cardinality,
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
            rational_sign=rational_sign,
            piecewise_data=piecewise_data,
            transformed_conic=transformed_conic,
            arbitrary_section=arbitrary_section,
        )

        return ProblemExtractionResult(
            is_successful=True,
            candidate_data=problem_data,
        )
