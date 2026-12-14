"""Strict contracts for STEM Visual pipeline, problem representation, rendering specs, and job messages."""

from __future__ import annotations

import math
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)

from app.schemas.assignment_generation import (
    QuestionKind,
    VerificationStatus,
)
from app.schemas.common import APIModel
from app.schemas.jobs import BaseJobMessage, JobType

# Messaging routing keys for independent STEM visual job execution
VISUAL_GENERATE_REQUESTED_ROUTING_KEY = "ai.visual.generate.requested"
VISUAL_GENERATE_PROGRESS_ROUTING_KEY = "ai.visual.generate.progress"
VISUAL_GENERATE_COMPLETED_ROUTING_KEY = "ai.visual.generate.completed"
VISUAL_GENERATE_DECIDED_ROUTING_KEY = "ai.visual.generate.decided"
VISUAL_GENERATE_FAILED_ROUTING_KEY = "ai.visual.generate.failed"


class StrictStemModel(APIModel):
    """Base model enforcing strict validation and immutability."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class VisualPolicy(StrEnum):
    """Policy governing visual generation requirement."""

    OFF = "off"
    AUTO = "auto"
    REQUIRED = "required"


class ScaleMode(StrEnum):
    """Rendering scale mode."""

    ILLUSTRATIVE = "illustrative"
    EXACT = "exact"


class VisualType(StrEnum):
    """Category of visual representation."""

    GEOMETRY_2D = "geometry2d"
    PLANE_GEOMETRY = "plane_geometry"
    FUNCTION_GRAPH = "function_graph"
    VARIATION_TABLE = "variation_table"
    SOLID_GEOMETRY = "solid_geometry"


class Necessity(StrEnum):
    """Necessity level of visual content."""

    OPTIONAL = "optional"
    REQUIRED = "required"


class VisualStatus(StrEnum):
    """Lifecycle status of visual generation."""

    PENDING = "PENDING"
    SPEC_GENERATED = "SPEC_GENERATED"
    RENDERING = "RENDERING"
    VERIFYING = "VERIFYING"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    APPROVED = "APPROVED"
    FAILED = "FAILED"
    NOT_REQUIRED = "NOT_REQUIRED"
    UNSUPPORTED = "UNSUPPORTED"
    DISABLED = "DISABLED"
    BLOCKED_BY_QUESTION = "BLOCKED_BY_QUESTION"
    REMOVED = "REMOVED"
    STALE = "STALE"


# --- 1. Typed Geometric Objects ---


class PointObject(StrictStemModel):
    """Point object representation."""

    id: str = Field(min_length=1)
    type: Literal["point"] = "point"


class SegmentObject(StrictStemModel):
    """Line segment object representation."""

    id: str = Field(min_length=1)
    type: Literal["segment"] = "segment"
    endpoints: tuple[str, str]


class LineObject(StrictStemModel):
    """Infinite line object representation."""

    id: str = Field(min_length=1)
    type: Literal["line"] = "line"
    through_points: tuple[str, str]


class TriangleObject(StrictStemModel):
    """Triangle object representation."""

    id: str = Field(min_length=1)
    type: Literal["triangle"] = "triangle"
    vertices: tuple[str, str, str]


class AngleObject(StrictStemModel):
    """Angle object representation."""

    id: str = Field(min_length=1)
    type: Literal["angle"] = "angle"
    vertex: str = Field(min_length=1)
    arms: tuple[str, str]


class CircleObject(StrictStemModel):
    """Circle object representation (V1B target, declared for schema completeness)."""

    id: str = Field(min_length=1)
    type: Literal["circle"] = "circle"
    center: str = Field(min_length=1)
    radius_segment: str | None = None


TypedGeometricObject = Annotated[
    PointObject
    | SegmentObject
    | LineObject
    | TriangleObject
    | AngleObject
    | CircleObject,
    Field(discriminator="type"),
]


# --- 2. Typed Problem Constraints ---


class ConstraintSource(StrEnum):
    """Origin of a constraint."""

    GIVEN = "given"
    DERIVED = "derived"


class RightAngleConstraint(StrictStemModel):
    """Perpendicularity constraint."""

    id: str = Field(min_length=1)
    type: Literal["rightAngle"] = "rightAngle"
    vertex: str = Field(min_length=1)
    arms: tuple[str, str]
    source: ConstraintSource = ConstraintSource.GIVEN


class LengthConstraint(StrictStemModel):
    """Segment length constraint."""

    id: str = Field(min_length=1)
    type: Literal["length"] = "length"
    target: str = Field(min_length=1)
    value: float = Field(gt=0)
    unit: str = Field(default="cm")
    source: ConstraintSource = ConstraintSource.GIVEN

    @field_validator("value")
    @classmethod
    def validate_finite_length(cls, v: float) -> float:
        """Reject NaN or Infinity values."""
        if math.isnan(v) or math.isinf(v):
            raise ValueError("length value must be a finite number")
        return v


class AngleValueConstraint(StrictStemModel):
    """Angle measure constraint."""

    id: str = Field(min_length=1)
    type: Literal["angleValue"] = "angleValue"
    target: str = Field(min_length=1)
    value: float = Field(gt=0, lt=360)
    unit: str = Field(default="degree")
    source: ConstraintSource = ConstraintSource.GIVEN

    @field_validator("value")
    @classmethod
    def validate_finite_angle(cls, v: float) -> float:
        """Reject NaN or Infinity values."""
        if math.isnan(v) or math.isinf(v):
            raise ValueError("angle value must be a finite number")
        return v


TypedProblemConstraint = Annotated[
    RightAngleConstraint | LengthConstraint | AngleValueConstraint,
    Field(discriminator="type"),
]


# --- 3. Problem Representation ---


class ProblemUnknown(StrictStemModel):
    """Target unknown value in the problem."""

    target: str = Field(min_length=1)
    quantity: str = Field(min_length=1)


class ProblemClaim(StrictStemModel):
    """Claim or statement to be evaluated."""

    statement_id: str = Field(min_length=1)
    content: str = Field(min_length=1)


class ConicChordData(StrictStemModel):
    """Geometric chord data for conic sections (e.g. focal chord with midpoint)."""

    focus: tuple[float, float] = (0.0, 0.0)
    focus_label: str = "F"
    point_a: tuple[float, float] = (0.0, 0.0)
    point_a_label: str = "A"
    point_b: tuple[float, float] = (0.0, 0.0)
    point_b_label: str = "B"
    midpoint: tuple[float, float] = (0.0, 0.0)
    midpoint_label: str = "M"
    line_label: str = "d"
    projection_axis: str = "y"
    projection_val: float = 0.0
    projection_label: str = ""


class ProblemData(StrictStemModel):
    """Structured mathematical representation of facts, constraints, and unknowns."""

    schema_version: str = Field(default="1.0")
    problem_version: int = Field(default=1, ge=1)
    domain: str = Field(default="math.geometry2d")
    objects: tuple[TypedGeometricObject, ...] = Field(default_factory=tuple)
    constraints: tuple[TypedProblemConstraint, ...] = Field(default_factory=tuple)
    unknowns: tuple[ProblemUnknown, ...] = Field(default_factory=tuple)
    claims: tuple[ProblemClaim, ...] = Field(default_factory=tuple)
    function_coefficients: tuple[float, float, float] | None = None
    graph_function_type: str | None = None
    graph_given_point: tuple[float, float] | None = None
    graph_given_line: tuple[float, float] | None = None
    graph_tangent_requested: bool = False
    graph_intersections_requested: bool = False
    variation_columns: tuple[tuple[str, str, str, str | None], ...] = ()
    visual_template: str | None = None
    linear_region: tuple[float, float, float, str] | None = None
    linear_system: tuple[tuple[float, float, float, str], ...] = ()
    schematic_kind: str | None = None
    # Lengths the stem gives each round solid: ("cylinder.r", "3 cm"), ("cone.l", "5 cm")...
    # A structured figure description (JSON) drawn by the generic renderer of its family.
    figure_ir: str | None = None
    unit_circle_angle: float | tuple[float, ...] | None = None
    wheel_data: tuple[float, float, float, float, float] | None = None
    sphere_data: tuple[float, float, float, float, float | None] | None = None
    conic_data: tuple[str, float, float] | None = None
    line_circle_data: (
        tuple[tuple[tuple[float, float, float], ...], tuple[float, float, float]] | None
    ) = None
    number_line_data: tuple[str, tuple[float, ...], tuple[bool, ...]] | None = None
    number_line_operation: str = ""
    number_line_result: tuple[tuple[float, float, bool, bool], ...] = ()
    number_line_parabola: bool = False
    venn_data: tuple[tuple[str, ...], str] | None = None
    venn_cardinality: tuple[int, int, int, int] | None = None
    conic_chord: ConicChordData | None = None
    graph_expression: str | None = None
    graph_domain_interval: tuple[float, float] | None = None
    graph_rational_coefficients: tuple[float, float, float, float] | None = None
    graph_variation_requested: bool = False
    graph_second_expression: str | None = None
    graph_tangent_x: tuple[float, ...] = ()
    graph_tangent_at_critical: bool = False
    graph_tangent_at_inflection: bool = False
    graph_normal_requested: bool = False
    graph_secant_points: tuple[tuple[float, float], tuple[float, float]] | None = None
    graph_shade_requested: bool = False
    graph_marked_points: tuple[tuple[float, float], ...] = ()
    graph_family_expressions: tuple[str, ...] = ()
    sign_quadratic: tuple[float, float, float] | None = None
    sign_graph_requested: bool = False
    sign_number_line_requested: bool = False
    rational_sign: tuple[float, float, float, float] | None = None
    piecewise_data: tuple[str, str, float, bool] | None = None
    transformed_conic: tuple[str, float, float, float, float, float] | None = None
    arbitrary_section: tuple[str, ...] | None = None
    # Normalized construction sentences for math.plane_construction figures.
    plane_construction: tuple[str, ...] | None = None
    # Right angles the student must prove ("line:A,B,C,D" / "angle:X,V,Y"); not marked.
    plane_claims: tuple[str, ...] = ()


# --- 4. Visual Requirement ---


class RequiredElementRef(StrictStemModel):
    """Typed required element in visual requirement."""

    element_id: str = Field(min_length=1)
    element_type: str = Field(min_length=1)


class ForbiddenBindingRef(StrictStemModel):
    """Forbidden data or answer binding in visual spec."""

    target_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class VisualRequirement(StrictStemModel):
    """Rules and constraints for generating visual representation."""

    visual_type: VisualType = VisualType.GEOMETRY_2D
    necessity: Necessity = Necessity.OPTIONAL
    required_elements: tuple[RequiredElementRef, ...] = Field(default_factory=tuple)
    must_not_include: tuple[ForbiddenBindingRef, ...] = Field(default_factory=tuple)
    scale_mode: ScaleMode = ScaleMode.ILLUSTRATIVE
    locale: str = Field(default="vi-VN")


# --- 5. Restricted Visual Spec & Typed Primitives ---


def _check_finite(value: float, name: str) -> float:
    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"{name} must be a finite number")
    return value


class PointElement(StrictStemModel):
    """Point primitive element in spec."""

    id: str = Field(min_length=1)
    type: Literal["point"] = "point"
    x: float
    y: float
    label: str | None = None
    visible: bool = True
    bindings: tuple[str, ...] = Field(default_factory=tuple)

    @field_validator("x", "y")
    @classmethod
    def validate_finite_coords(cls, v: float) -> float:
        """Reject NaN or Infinity coordinates."""
        return _check_finite(v, "coordinate")


class SegmentElement(StrictStemModel):
    """Segment primitive element in spec."""

    id: str = Field(min_length=1)
    type: Literal["segment"] = "segment"
    from_point: str = Field(min_length=1)
    to_point: str = Field(min_length=1)
    label: str | None = None
    style: Literal["solid", "dashed"] = "solid"
    arrow_end: bool = False
    bindings: tuple[str, ...] = Field(default_factory=tuple)


class PolylineElement(StrictStemModel):
    """A bounded, compiler-owned line or smooth sampled curve without point dots."""

    id: str = Field(min_length=1)
    type: Literal["polyline"] = "polyline"
    points: tuple[tuple[float, float], ...] = Field(min_length=2, max_length=256)
    style: Literal["solid", "dashed"] = "solid"
    bindings: tuple[str, ...] = Field(default_factory=tuple)

    @field_validator("points")
    @classmethod
    def validate_points(
        cls, points: tuple[tuple[float, float], ...]
    ) -> tuple[tuple[float, float], ...]:
        """Validate polyline points coordinates are finite numbers."""
        if any(not math.isfinite(x) or not math.isfinite(y) for x, y in points):
            raise ValueError("polyline coordinates must be finite")
        return points


class LineElement(StrictStemModel):
    """Line primitive element in spec."""

    id: str = Field(min_length=1)
    type: Literal["line"] = "line"
    through_point1: str = Field(min_length=1)
    through_point2: str = Field(min_length=1)
    label: str | None = None
    bindings: tuple[str, ...] = Field(default_factory=tuple)


class RightAngleMarkerElement(StrictStemModel):
    """Right-angle marker primitive element in spec."""

    id: str = Field(min_length=1)
    type: Literal["rightAngleMarker"] = "rightAngleMarker"
    vertex: str = Field(min_length=1)
    arm1: str = Field(min_length=1)
    arm2: str = Field(min_length=1)
    bindings: tuple[str, ...] = Field(default_factory=tuple)


class LabelElement(StrictStemModel):
    """Text label primitive element in spec."""

    id: str = Field(min_length=1)
    type: Literal["label"] = "label"
    text: str = Field(min_length=1, max_length=200)
    x: float
    y: float
    bindings: tuple[str, ...] = Field(default_factory=tuple)

    @field_validator("x", "y")
    @classmethod
    def validate_finite_label_coords(cls, v: float) -> float:
        """Reject NaN or Infinity coordinates."""
        return _check_finite(v, "label coordinate")


TypedSpecElement = Annotated[
    PointElement
    | SegmentElement
    | PolylineElement
    | LineElement
    | RightAngleMarkerElement
    | LabelElement,
    Field(discriminator="type"),
]


class ViewportLayout(StrictStemModel):
    """Viewport and layout bounds configuration."""

    width: float = Field(default=800.0, gt=0, le=2048)
    height: float = Field(default=600.0, gt=0, le=2048)
    margin: float = Field(default=20.0, ge=0)

    @field_validator("width", "height", "margin")
    @classmethod
    def validate_finite_dimensions(cls, v: float) -> float:
        """Reject NaN or Infinity layout dimensions."""
        return _check_finite(v, "layout dimension")


class VisualSpec(StrictStemModel):
    """Strict, non-executable representation of visual layout and elements."""

    schema_version: str = Field(default="1.0")
    problem_version: int = Field(default=1, ge=1)
    visual_type: VisualType = VisualType.GEOMETRY_2D
    scale_mode: ScaleMode = ScaleMode.ILLUSTRATIVE
    elements: tuple[TypedSpecElement, ...] = Field(default_factory=tuple)
    layout: ViewportLayout = Field(default_factory=ViewportLayout)


# --- 6. Artifact References & Gate Reports ---


class ArtifactRef(StrictStemModel):
    """Pointer reference to an object storage artifact."""

    object_key: str = Field(min_length=1)
    storage_profile_id: str | None = None
    size_bytes: int | None = Field(default=None, gt=0)
    mime_type: str = Field(min_length=1)
    checksum_sha256: str = Field(
        min_length=64, max_length=64, pattern=r"^[a-fA-F0-9]{64}$"
    )
    dimensions: tuple[int, int] | None = None

    @field_validator("dimensions")
    @classmethod
    def validate_positive_dimensions(
        cls, v: tuple[int, int] | None
    ) -> tuple[int, int] | None:
        """Verify artifact dimensions are positive integers."""
        if v is not None:
            w, h = v
            if w <= 0 or h <= 0:
                raise ValueError("artifact dimensions must be positive integers")
        return v


class VisualVerificationReport(StrictStemModel):
    """Report detailing verification findings for a specific gate."""

    passed: bool
    operation_id: UUID | None = None
    question_id: UUID | None = None
    question_version: int | None = None
    question_snapshot_hash: str | None = None
    visual_id: UUID | None = None
    visual_version: int | None = None
    rule_codes: tuple[str, ...] = ()
    gate_id: str = Field(min_length=1)
    findings: tuple[str, ...] = Field(default_factory=tuple)
    verifier_version: str = Field(default="1.0")
    error_code: str | None = None
    detail_code: str | None = None


# --- 7. Dedicated Deeply Immutable Question Snapshot DTOs ---


class SnapshotMcqChoice(StrictStemModel):
    """Deeply immutable choice element for snapshot DTO."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str = Field(min_length=1, max_length=4)
    content: str = Field(min_length=1)


class SnapshotTrueFalseStatement(StrictStemModel):
    """Deeply immutable True/False statement element for snapshot DTO."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    content: str = Field(min_length=1)
    is_correct: bool | None = None
    model_is_correct: bool | None = None


class SnapshotSemanticCheckpoint(StrictStemModel):
    """Deeply immutable checkpoint element for Essay solution DTO."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    step_order: int = Field(default=1, ge=1)
    name: str = Field(min_length=1)
    expected_outcome: str = Field(min_length=1)
    detailed_explanation: str | None = None
    criteria: str = Field(default="")
    max_score: float = Field(default=0.0, ge=0.0)
    is_mandatory: bool = Field(default=True)
    relative_weight: float | None = Field(default=None)


class SnapshotSolutionMethod(StrictStemModel):
    """Deeply immutable SolutionMethod representation for snapshot DTO."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    method_id: str = Field(default="M01", min_length=1)
    method_name: str = Field(default="Cách giải chính", min_length=1)
    is_primary: bool = Field(default=True)
    checkpoints: tuple[SnapshotSemanticCheckpoint, ...] = Field(default_factory=tuple)


class TeacherVerification(StrictStemModel):
    """Teacher confirmation bound to one immutable question revision."""

    verified_by_user_id: UUID
    verified_at: datetime


class FinalQuestionSnapshot(StrictStemModel):
    """Deeply immutable snapshot DTO of verified question text, choices, and solution payload."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    job_id: str = Field(min_length=1)
    sequence: int = Field(ge=1)
    question_version: int = Field(default=1, ge=1)
    backend_question_id: str | None = None
    question_type: QuestionKind
    stem: str = Field(min_length=1)
    choices: tuple[SnapshotMcqChoice, ...] = Field(default_factory=tuple)
    correct_labels: tuple[str, ...] = Field(default_factory=tuple)
    statements: tuple[SnapshotTrueFalseStatement, ...] = Field(default_factory=tuple)
    solution_method: SnapshotSolutionMethod | None = None
    final_answer: str = ""
    solution: str = ""
    verification_status: VerificationStatus
    teacher_verification: TeacherVerification | None = None
    reject_reasons: tuple[str, ...] = Field(default_factory=tuple)
    snapshot_hash: str = Field(min_length=1)
    figure_source: str | None = None
    visual_role: str = "none"
    # Worker-only: the figure restated in the construction grammar (see
    # construction_rewriter). Never serialized, so it cannot change the snapshot hash.
    construction_text: str | None = Field(default=None, exclude=True)

    @property
    def carries_figure_data(self) -> bool:
        """True when the figure holds data that the stem deliberately omits."""
        return self.visual_role == "data" and bool((self.figure_source or "").strip())

    @property
    def visual_source(self) -> str:
        """Text the templates parse: a guarded rewrite, hidden figure data, else the stem."""
        if self.construction_text:
            return self.construction_text
        return (
            (self.figure_source or "").strip()
            if self.carries_figure_data or self.draws_scaffold
            else self.stem
        )

    @property
    def draws_scaffold(self) -> bool:
        """True when the stem states the data and the figure source only fixes the drawing."""
        return self.visual_role == "scaffold" and bool(
            (self.figure_source or "").strip()
        )


class VisualResultManifest(StrictStemModel):
    """Complete, audit-ready result manifest for a visual generation attempt."""

    visual_id: str = Field(min_length=1)
    schema_version: int = 1
    operation_id: UUID | None = None
    assignment_job_id: UUID | None = None
    source_sequence: int | None = None
    snapshot_hash_profile: str | None = None
    necessity: Necessity | None = None
    template_id: str | None = None
    template_version: str | None = None
    config_version: str | None = None
    problem_hash: str | None = None
    requirement_hash: str | None = None
    spec_hash: str | None = None
    snapshot_ref: ArtifactRef | None = None
    report_ref: ArtifactRef | None = None
    audit_ref: ArtifactRef | None = None
    visual_version: int = Field(default=1, ge=1)
    question_id: str | None = None
    question_version: int = Field(default=1, ge=1)
    problem_version: int = Field(default=1, ge=1)
    question_snapshot_hash: str = Field(min_length=1)
    input_hash: str = Field(min_length=1)
    output_hash: str | None = None
    status: VisualStatus
    error_code: str | None = None
    detail_code: str | None = None
    integration_risk_id: str | None = None
    failed_stage: str | None = None
    spec_version: str = Field(default="1.0")
    renderer_version: str = Field(default="1.0")
    problem_ref: ArtifactRef | None = None
    requirement_ref: ArtifactRef | None = None
    spec_ref: ArtifactRef | None = None
    output_ref: ArtifactRef | None = None
    preview_ref: ArtifactRef | None = None
    verification_reports: tuple[VisualVerificationReport, ...] = Field(
        default_factory=tuple
    )
    attempt: int = Field(default=1, ge=1)
    retryable: bool = False

    @model_validator(mode="before")
    @classmethod
    def drop_legacy_source_render(cls, data: Any) -> Any:
        """Manifests stored before native SVG carried an always-empty TeX source ref."""
        if isinstance(data, dict):
            data = {
                key: value
                for key, value in data.items()
                if key not in ("sourceRenderRef", "source_render_ref")
            }
        return data

    @model_validator(mode="after")
    def validate_manifest_gates_and_status(self) -> VisualResultManifest:
        """Validate gate uniqueness, gate outcomes, and REVIEW_REQUIRED preconditions."""
        # 1. Reject duplicate gate IDs with conflicting or redundant reports
        seen_gates: set[str] = set()
        for report in self.verification_reports:
            if report.gate_id in seen_gates:
                raise ValueError(
                    f"Duplicate verification report for gate '{report.gate_id}'. Each gate must produce exactly one report."
                )
            seen_gates.add(report.gate_id)

        # 2. REVIEW_REQUIRED preconditions
        if self.status == VisualStatus.REVIEW_REQUIRED:
            if not self.output_ref:
                raise ValueError("REVIEW_REQUIRED status must contain valid output_ref")
            if not self.verification_reports:
                raise ValueError(
                    "REVIEW_REQUIRED status must contain verification reports"
                )
            # Mandatory gates: G7 (Output structure), G8 (Full consistency), G9 (Answer leakage)
            mandatory_gates = {"G7", "G8", "G9"}
            passed_gates = {r.gate_id for r in self.verification_reports if r.passed}
            missing_or_failed = mandatory_gates - passed_gates
            if missing_or_failed:
                raise ValueError(
                    f"REVIEW_REQUIRED status requires passed reports for mandatory gates: {sorted(missing_or_failed)}"
                )
        return self


# --- 8. Standalone Job Messages ---


class SourceVisualIdentity(StrictStemModel):
    """Identity pointer for a source visual version when triggering a regenerate job."""

    source_visual_id: str = Field(min_length=1)
    source_visual_version: int = Field(ge=1)


class VisualMessageBinding(BaseJobMessage):
    """Versioned Backend-owned binding shared by visual requests and events."""

    schema_version: Literal[1, 2] = 1  # type: ignore[assignment]  # v2 extends the shared v1 envelope.
    operation_id: UUID | None = None
    assignment_job_id: UUID | None = None
    source_sequence: int | None = Field(default=None, ge=1)
    question_id: UUID | None = None
    question_version: int = Field(default=1, ge=1)
    question_snapshot_hash: str | None = None
    snapshot_hash_profile: str | None = None
    visual_id: str | None = None
    visual_version: int = Field(default=1, ge=1)

    @model_serializer(mode="wrap")
    def serialize_legacy_binding(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        """Keep v1 output unchanged while v2 emits explicit Backend bindings."""
        data = handler(self)
        if self.schema_version == 2:
            data.pop("integrationRiskId", None)
            data.pop("integration_risk_id", None)
        if self.schema_version == 1:
            fields = (
                "operation_id",
                "assignment_job_id",
                "source_sequence",
                "question_id",
                "snapshot_hash_profile",
                "visual_version",
                "deadline_at",
                "manifest_ref",
                "retryable",
                "necessity",
                "question_version",
                "question_snapshot_hash",
                "visual_id",
            )
            legacy_fields = {
                "VisualGenerationRequested": set(),
                "VisualGenerationProgress": {"visual_id"},
                "VisualGenerationCompleted": set(),
                "VisualGenerationDecided": {
                    "necessity",
                    "question_version",
                    "question_snapshot_hash",
                },
                "VisualGenerationFailed": {
                    "necessity",
                    "visual_id",
                    "question_version",
                    "question_snapshot_hash",
                },
            }.get(self.__class__.__name__, set())
            for field in fields:
                if field not in legacy_fields:
                    alias = self.__class__.model_fields.get(field)
                    data.pop(field, None)
                    if alias:
                        data.pop(alias.alias or field, None)
        return data

    @model_validator(mode="after")
    def validate_backend_binding(self) -> VisualMessageBinding:
        """Reject incomplete production bindings instead of guessing identities."""
        fields = (
            "operation_id",
            "assignment_job_id",
            "source_sequence",
            "question_id",
            "question_snapshot_hash",
            "snapshot_hash_profile",
            "visual_id",
        )
        if self.schema_version == 2:
            if any(getattr(self, field) is None for field in fields):
                raise ValueError("Visual v2 requires complete Backend binding")
            if (
                self.question_snapshot_hash is None
                or len(self.question_snapshot_hash) != 64
                or any(c not in "0123456789abcdef" for c in self.question_snapshot_hash)
            ):
                raise ValueError("Visual v2 requires lowercase SHA-256 snapshot hash")
            UUID(str(self.visual_id))
            supplied = self.model_fields_set
            if not {"question_version", "visual_version"}.issubset(supplied):
                raise ValueError(
                    "Visual v2 requires explicit question and visual versions"
                )
        elif any(
            getattr(self, field) is not None
            for field in (
                "operation_id",
                "assignment_job_id",
                "source_sequence",
                "question_id",
                "snapshot_hash_profile",
            )
        ):
            raise ValueError("Backend binding requires visual schemaVersion 2")
        return self


class VisualGenerationRequested(VisualMessageBinding):
    """Payload requested when enqueueing a standalone visual generation job."""

    model_config = ConfigDict(extra="forbid")

    job_type: Literal[JobType.VISUAL_GENERATE] = JobType.VISUAL_GENERATE
    idempotency_key: str = Field(min_length=1)
    question_snapshot: FinalQuestionSnapshot | None = None
    snapshot_artifact_ref: ArtifactRef | None = None
    visual_policy: VisualPolicy = VisualPolicy.OFF
    source_visual: SourceVisualIdentity | None = None
    deadline_at: datetime | None = None

    @model_validator(mode="after")
    def validate_exactly_one_snapshot_source(self) -> VisualGenerationRequested:
        """Verify exactly one snapshot source is provided (either inline snapshot OR artifact ref)."""
        if self.schema_version == 2 and (
            self.deadline_at is None or self.deadline_at.utcoffset() is None
        ):
            raise ValueError("Visual v2 requires timezone-aware deadlineAt")
        if self.schema_version == 2 and "visual_policy" not in self.model_fields_set:
            raise ValueError("Visual v2 requires explicit visualPolicy")
        has_snapshot = self.question_snapshot is not None
        has_ref = self.snapshot_artifact_ref is not None

        if not has_snapshot and not has_ref:
            raise ValueError(
                "VisualGenerationRequested requires either question_snapshot or snapshot_artifact_ref"
            )
        if has_snapshot and has_ref:
            raise ValueError(
                "VisualGenerationRequested cannot specify both question_snapshot and snapshot_artifact_ref simultaneously. Provide exactly one snapshot source."
            )
        return self


class VisualGenerationProgress(VisualMessageBinding):
    """Progress event payload during visual pipeline execution."""

    model_config = ConfigDict(extra="forbid")

    job_type: Literal[JobType.VISUAL_GENERATE] = JobType.VISUAL_GENERATE
    visual_id: str = Field(min_length=1)
    stage: str = Field(min_length=1)
    attempt: int = Field(ge=1)


class VisualGenerationCompleted(VisualMessageBinding):
    """Completed event payload containing the final audit manifest for REVIEW_REQUIRED questions."""

    model_config = ConfigDict(extra="forbid")

    job_type: Literal[JobType.VISUAL_GENERATE] = JobType.VISUAL_GENERATE
    manifest: VisualResultManifest
    manifest_ref: ArtifactRef | None = None
    necessity: Necessity | None = None

    @model_validator(mode="after")
    def validate_completed_status(self) -> VisualGenerationCompleted:
        """Verify completed event only carries REVIEW_REQUIRED status."""
        valid_completed_statuses = {VisualStatus.REVIEW_REQUIRED}
        if self.schema_version == 2:
            expected = (
                str(self.question_id),
                self.question_version,
                self.question_snapshot_hash,
                self.visual_id,
                self.visual_version,
            )
            if self.necessity is None:
                raise ValueError("Visual v2 completed requires resolved necessity")
            actual = (
                self.manifest.question_id,
                self.manifest.question_version,
                self.manifest.question_snapshot_hash,
                self.manifest.visual_id,
                self.manifest.visual_version,
            )
            if actual != expected:
                raise ValueError("Completed manifest does not match Backend binding")
        if self.manifest.status not in valid_completed_statuses:
            raise ValueError(
                f"VisualGenerationCompleted cannot carry manifest status '{self.manifest.status}'. Allowed: {sorted(valid_completed_statuses)}"
            )
        return self


class VisualGenerationDecided(VisualMessageBinding):
    """Terminal decision payload for non-artifact outcomes (NOT_REQUIRED, DISABLED, UNSUPPORTED, BLOCKED_BY_QUESTION, STALE)."""

    model_config = ConfigDict(extra="forbid")

    job_type: Literal[JobType.VISUAL_GENERATE] = JobType.VISUAL_GENERATE
    question_snapshot_hash: str = Field(min_length=1)
    question_version: int = Field(default=1, ge=1)
    status: VisualStatus
    necessity: Necessity | None = None
    decision_reason: str = Field(min_length=1)
    detail_code: str | None = None
    integration_risk_id: str | None = None

    @model_validator(mode="after")
    def validate_decision_status(self) -> VisualGenerationDecided:
        """Verify decided event carries valid non-artifact decision status."""
        allowed_decision_statuses = {
            VisualStatus.NOT_REQUIRED,
            VisualStatus.DISABLED,
            VisualStatus.UNSUPPORTED,
            VisualStatus.BLOCKED_BY_QUESTION,
            VisualStatus.STALE,
        }
        if self.status not in allowed_decision_statuses:
            raise ValueError(
                f"VisualGenerationDecided status '{self.status}' is not a valid non-artifact decision status. Allowed: {sorted(allowed_decision_statuses)}"
            )
        return self


class VisualGenerationFailed(VisualMessageBinding):
    """Terminal failure event payload."""

    model_config = ConfigDict(extra="forbid")

    job_type: Literal[JobType.VISUAL_GENERATE] = JobType.VISUAL_GENERATE
    visual_id: str = Field(min_length=1)
    question_snapshot_hash: str = Field(min_length=1)
    question_version: int = Field(default=1, ge=1)
    necessity: Necessity | None = None
    failed_stage: str = Field(min_length=1)
    gate_id: str | None = None
    error_code: str = Field(min_length=1)
    detail_code: str | None = None
    integration_risk_id: str | None = None
    attempt: int = Field(default=1, ge=1)
    retryable: bool = False
