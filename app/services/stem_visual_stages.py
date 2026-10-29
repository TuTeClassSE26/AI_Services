"""Stable stage protocol boundaries for STEM Visual Generation Pipeline.

This module defines typed outcome DTOs and protocols for snapshot adaptation,
need assessment, problem extraction/validation, requirement building,
and spec generation/validation (Gates G0 - G5).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.schemas.assignment_generation import TeacherRequest
from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    Necessity,
    ProblemData,
    VisualPolicy,
    VisualRequirement,
    VisualResultManifest,
    VisualSpec,
    VisualStatus,
    VisualVerificationReport,
)

# ==========================================
# 1. INTERMEDIATE VALUE TYPES & STAGE OUTCOMES
# ==========================================


@dataclass(frozen=True, slots=True)
class SnapshotEligibilityResult:
    """Outcome of G1 Snapshot Eligibility check."""

    is_eligible: bool
    snapshot: FinalQuestionSnapshot | None = None
    canonical_hash: str = ""
    rejection_reason: str | None = None
    detail_code: str | None = None


@dataclass(frozen=True, slots=True)
class NeedAssessmentResult:
    """Outcome of G0 & G2 Need Assessment check."""

    status: VisualStatus  # REVIEW_REQUIRED, NOT_REQUIRED, UNSUPPORTED, DISABLED, BLOCKED_BY_QUESTION
    is_required: bool
    necessity: Necessity = Necessity.OPTIONAL
    reason: str = ""
    detail_code: str | None = None


@dataclass(frozen=True, slots=True)
class ProblemExtractionResult:
    """Outcome of candidate ProblemData extraction from final snapshot."""

    is_successful: bool
    candidate_data: ProblemData | None = None
    error_message: str | None = None
    detail_code: str | None = None


@dataclass(frozen=True, slots=True)
class ProblemValidationResult:
    """Outcome of G3 Problem Data validation."""

    is_valid: bool
    validated_data: ProblemData | None = None
    canonical_hash: str = ""
    findings: tuple[str, ...] = ()
    error_code: str | None = None
    detail_code: str | None = None


@dataclass(frozen=True, slots=True)
class RequirementBuildResult:
    """Outcome of G4 Visual Requirement construction."""

    is_successful: bool
    requirement: VisualRequirement | None = None
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class SpecGenerationResult:
    """Outcome of Spec Generation from Requirement & Problem Data."""

    is_successful: bool
    spec: VisualSpec | None = None
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class SpecValidationResult:
    """Outcome of G5 Visual Spec validation."""

    is_valid: bool
    validated_spec: VisualSpec | None = None
    findings: tuple[str, ...] = ()
    error_code: str | None = None
    detail_code: str | None = None


@dataclass(frozen=True, slots=True)
class RenderResult:
    """Outcome of G6 trusted render stage."""

    is_successful: bool
    output_bytes: bytes = b""
    mime_type: str = "image/svg+xml"
    width: float = 800.0
    height: float = 600.0
    rendered_elements: tuple[str, ...] = ()
    error_message: str | None = None
    detail_code: str | None = None
    source_tex: str | None = None
    renderer_engine: str = "native_svg"


@dataclass(frozen=True, slots=True)
class VerificationStageResult:
    """Outcome of downstream verification gates G7, G8, G9."""

    gate_id: str
    passed: bool
    findings: tuple[str, ...] = ()
    error_code: str | None = None
    detail_code: str | None = None


@dataclass(frozen=True, slots=True)
class StoredArtifactsResult:
    """Outcome of G10 artifact storage persistence."""

    is_successful: bool
    manifest: VisualResultManifest | None = None
    error_message: str | None = None
    detail_code: str | None = None


# ==========================================
# 2. STAGE PROTOCOLS (G0 - G10)
# ==========================================


class SnapshotAdapterProtocol(Protocol):
    """Adapter verifying and extracting immutable FinalQuestionSnapshot (G1)."""

    def adapt_and_verify(
        self,
        snapshot: FinalQuestionSnapshot,
        expected_hash: str | None = None,
    ) -> SnapshotEligibilityResult:
        """Verify snapshot eligibility, upstream status, and canonical hash consistency."""
        ...


class NeedAssessorProtocol(Protocol):
    """Evaluates question stem and policy to determine if visual generation is needed/supported (G0, G2)."""

    def assess_need(
        self,
        snapshot: FinalQuestionSnapshot,
        policy: VisualPolicy = VisualPolicy.OFF,
        request: TeacherRequest | None = None,
    ) -> NeedAssessmentResult:
        """Determine necessity, visual status, and supportability for the given snapshot."""
        ...


class ProblemExtractorProtocol(Protocol):
    """Extracts structured mathematical candidate ProblemData from final question text."""

    async def extract_problem_data(
        self,
        snapshot: FinalQuestionSnapshot,
    ) -> ProblemExtractionResult:
        """Extract geometric objects, constraints, and unknowns from immutable snapshot."""
        ...


class ProblemValidatorProtocol(Protocol):
    """Validates math facts, non-degeneracy, givens vs derived facts, and stem/reference consistency (G3)."""

    def validate_problem(
        self,
        snapshot: FinalQuestionSnapshot,
        candidate_data: ProblemData,
    ) -> ProblemValidationResult:
        """Verify factual accuracy, non-degeneracy, and semantic consistency against snapshot."""
        ...


class RequirementBuilderProtocol(Protocol):
    """Builds VisualRequirement defining mandatory elements and forbidden answer leakage (G4)."""

    def build_requirement(
        self,
        problem_data: ProblemData,
        policy: VisualPolicy = VisualPolicy.AUTO,
        necessity: Necessity = Necessity.OPTIONAL,
    ) -> RequirementBuildResult:
        """Construct visual requirement rules, scale mode, and forbidden bindings."""
        ...


class SpecGeneratorProtocol(Protocol):
    """Generates restricted non-executable VisualSpec from ProblemData and VisualRequirement."""

    async def generate_spec(
        self,
        problem_data: ProblemData,
        requirement: VisualRequirement,
        attempt: int = 1,
        repair_findings: tuple[str, ...] = (),
    ) -> SpecGenerationResult:
        """Produce typed layout primitives, point coordinates, segments, and labels."""
        ...


class SpecValidatorProtocol(Protocol):
    """Validates VisualSpec schema, allowed primitives, layout bounds, and leakage prevention (G5)."""

    def validate_spec(
        self,
        spec: VisualSpec,
        problem_data: ProblemData,
        requirement: VisualRequirement,
    ) -> SpecValidationResult:
        """Verify strict element constraints, non-executable payload, bounds, and forbidden bindings."""
        ...


class VisualRendererProtocol(Protocol):
    """Trusted renderer transforming VisualSpec into deterministic vector output (G6)."""

    def render(self, spec: VisualSpec) -> RenderResult:
        """Render spec into safe SVG bytes and element manifest."""
        ...


class VisualVerifierProtocol(Protocol):
    """Verifies output layout G7, fact consistency G8, and answer leakage prevention G9."""

    def verify_output(
        self,
        snapshot: FinalQuestionSnapshot,
        problem_data: ProblemData,
        requirement: VisualRequirement,
        spec: VisualSpec,
        render_result: RenderResult,
    ) -> tuple[VerificationStageResult, ...]:
        """Perform G7, G8, and G9 verification checks."""
        ...


class ArtifactStoreProtocol(Protocol):
    """Persists immutable visual artifacts and generates complete manifest (G10)."""

    async def persist_visual_artifacts(
        self,
        job_id: str,
        visual_id: str,
        visual_version: int,
        snapshot: FinalQuestionSnapshot,
        problem_data: ProblemData,
        requirement: VisualRequirement,
        spec: VisualSpec,
        render_result: RenderResult,
        verification_reports: tuple[VisualVerificationReport, ...],
        status: VisualStatus = VisualStatus.REVIEW_REQUIRED,
    ) -> StoredArtifactsResult:
        """Persist problem, requirement, spec, output, and verification artifacts."""
        ...
