"""STEM Visual Pipeline orchestrator for G0 to G5 gates with bounded repair."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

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
)
from app.services.stem_visual.artifact_store import LocalArtifactStore
from app.services.stem_visual.construction_rewriter import ConstructionRewriterProtocol
from app.services.stem_visual.need_assessor import DefaultNeedAssessor
from app.services.stem_visual.problem_extractor import RuleBasedProblemExtractor
from app.services.stem_visual.problem_validator import DefaultProblemValidator
from app.services.stem_visual.renderer import TrustedSvgRenderer
from app.services.stem_visual.requirement_builder import DefaultRequirementBuilder
from app.services.stem_visual.snapshot_adapter import DefaultSnapshotAdapter
from app.services.stem_visual.spec_generator import RuleBasedSpecGenerator
from app.services.stem_visual.spec_validator import DefaultSpecValidator
from app.services.stem_visual.verifier import DefaultVisualVerifier
from app.services.stem_visual_stages import (
    ArtifactStoreProtocol,
    NeedAssessorProtocol,
    ProblemExtractorProtocol,
    ProblemValidatorProtocol,
    RenderResult,
    RequirementBuilderProtocol,
    SnapshotAdapterProtocol,
    SpecGeneratorProtocol,
    SpecValidatorProtocol,
    VisualRendererProtocol,
    VisualVerifierProtocol,
)


@dataclass(frozen=True, slots=True)
class PipelineStageResult:
    """Outcome of G0-G10 visual pipeline execution."""

    is_successful: bool
    status: VisualStatus
    snapshot_hash: str = ""
    necessity: Necessity | None = Necessity.OPTIONAL
    is_required: bool | None = False
    problem_data: ProblemData | None = None
    requirement: VisualRequirement | None = None
    spec: VisualSpec | None = None
    render_result: RenderResult | None = None
    manifest: VisualResultManifest | None = None
    error_code: str | None = None
    detail_code: str | None = None
    failed_stage: str | None = None
    gate_id: str | None = None
    reason: str = ""
    findings: tuple[str, ...] = ()
    attempt_history: tuple[tuple[int, str, tuple[str, ...], str], ...] = ()


class StemVisualPipeline:
    """Orchestrator for G0-G10 STEM visual generation gates."""

    def __init__(
        self,
        snapshot_adapter: SnapshotAdapterProtocol | None = None,
        need_assessor: NeedAssessorProtocol | None = None,
        problem_extractor: ProblemExtractorProtocol | None = None,
        problem_validator: ProblemValidatorProtocol | None = None,
        requirement_builder: RequirementBuilderProtocol | None = None,
        spec_generator: SpecGeneratorProtocol | None = None,
        spec_validator: SpecValidatorProtocol | None = None,
        renderer: VisualRendererProtocol | None = None,
        verifier: VisualVerifierProtocol | None = None,
        artifact_store: ArtifactStoreProtocol | None = None,
        max_spec_repairs: int = 2,
        construction_rewriter: ConstructionRewriterProtocol | None = None,
    ) -> None:
        if (
            isinstance(max_spec_repairs, bool)
            or not isinstance(max_spec_repairs, int)
            or not (0 <= max_spec_repairs <= 2)
        ):
            raise ValueError(
                f"max_spec_repairs config invalid: expected integer between 0 and 2, got {max_spec_repairs!r}"
            )
        self.snapshot_adapter = snapshot_adapter or DefaultSnapshotAdapter()
        self.need_assessor = need_assessor or DefaultNeedAssessor()
        self.problem_extractor = problem_extractor or RuleBasedProblemExtractor()
        self.problem_validator = problem_validator or DefaultProblemValidator()
        self.requirement_builder = requirement_builder or DefaultRequirementBuilder()
        self.spec_generator = spec_generator or RuleBasedSpecGenerator()
        self.spec_validator = spec_validator or DefaultSpecValidator()
        self.renderer = renderer or TrustedSvgRenderer()
        self.verifier = verifier or DefaultVisualVerifier()
        self.artifact_store = artifact_store or LocalArtifactStore()
        self.max_spec_repairs = max_spec_repairs
        self.construction_rewriter = construction_rewriter

    async def run_pipeline(
        self,
        snapshot: FinalQuestionSnapshot,
        policy: VisualPolicy = VisualPolicy.OFF,
        request: TeacherRequest | None = None,
        expected_hash: str | None = None,
    ) -> PipelineStageResult:
        """Run G0-G5 pipeline stages with bounded repair."""
        # --- Stage G1: Snapshot Eligibility ---
        g1_res = self.snapshot_adapter.adapt_and_verify(
            snapshot, expected_hash=expected_hash
        )
        if not g1_res.is_eligible:
            g1_is_req = True if policy == VisualPolicy.REQUIRED else None
            g1_nec = Necessity.REQUIRED if policy == VisualPolicy.REQUIRED else None
            return PipelineStageResult(
                is_successful=False,
                status=VisualStatus.BLOCKED_BY_QUESTION,
                snapshot_hash=g1_res.canonical_hash or snapshot.snapshot_hash,
                necessity=g1_nec,
                is_required=g1_is_req,
                error_code="BLOCKED_BY_QUESTION",
                detail_code=g1_res.detail_code or "SNAPSHOT_INELIGIBLE",
                failed_stage="G1",
                gate_id="G1",
                reason=g1_res.rejection_reason or "Question snapshot is not eligible",
            )

        canonical_hash = g1_res.canonical_hash

        # Optional: restate an unfamiliar plane-geometry text in the solver grammar.
        # G1 already bound the original snapshot; the rewrite is guarded and only
        # changes the text later stages parse, never the question or its hash.
        if self.construction_rewriter is not None and policy != VisualPolicy.OFF:
            rewritten = await self.construction_rewriter.rewrite(snapshot, policy)
            if rewritten:
                snapshot = snapshot.model_copy(update={"construction_text": rewritten})

        # --- Stage G0 / G2: Need & Capability Assessment ---
        g2_res = self.need_assessor.assess_need(
            snapshot, policy=policy, request=request
        )
        if g2_res.status in (
            VisualStatus.NOT_REQUIRED,
            VisualStatus.UNSUPPORTED,
            VisualStatus.DISABLED,
        ):
            return PipelineStageResult(
                is_successful=True,
                status=g2_res.status,
                snapshot_hash=canonical_hash,
                necessity=g2_res.necessity,
                is_required=g2_res.is_required,
                detail_code=g2_res.detail_code,
                reason=g2_res.reason,
            )

        # --- Stage Candidate Extraction ---
        extract_res = await self.problem_extractor.extract_problem_data(snapshot)
        if not extract_res.is_successful or not extract_res.candidate_data:
            return PipelineStageResult(
                is_successful=False,
                status=VisualStatus.FAILED,
                snapshot_hash=canonical_hash,
                necessity=g2_res.necessity,
                is_required=g2_res.is_required,
                error_code="PROBLEM_EXTRACTION_FAILED",
                detail_code=extract_res.detail_code or "PROBLEM_EXTRACTION_FAILED",
                failed_stage="G3",
                gate_id="G3",
                reason=extract_res.error_message
                or "Failed to extract candidate problem data",
            )

        # --- Stage G3: Problem Data Validation ---
        g3_res = self.problem_validator.validate_problem(
            snapshot, extract_res.candidate_data
        )
        if not g3_res.is_valid or not g3_res.validated_data:
            return PipelineStageResult(
                is_successful=False,
                status=VisualStatus.FAILED,
                snapshot_hash=canonical_hash,
                necessity=g2_res.necessity,
                is_required=g2_res.is_required,
                error_code=g3_res.error_code or "PROBLEM_INVALID",
                detail_code=g3_res.detail_code or "PROBLEM_VALIDATION_FAILED",
                failed_stage="G3",
                gate_id="G3",
                reason="Problem data validation failed",
                findings=g3_res.findings,
            )

        validated_problem_data = g3_res.validated_data

        # --- Stage G4: Requirement Construction ---
        g4_res = self.requirement_builder.build_requirement(
            validated_problem_data, policy=policy, necessity=g2_res.necessity
        )
        if not g4_res.is_successful or not g4_res.requirement:
            return PipelineStageResult(
                is_successful=False,
                status=VisualStatus.FAILED,
                snapshot_hash=canonical_hash,
                necessity=g2_res.necessity,
                is_required=g2_res.is_required,
                error_code="REQUIREMENT_BUILD_FAILED",
                failed_stage="G4",
                gate_id="G4",
                reason=g4_res.error_message or "Failed to build visual requirement",
            )

        visual_requirement = g4_res.requirement

        # --- Stage G5: Spec Generation & Validation (Bounded Repair Loop) ---
        attempt = 1
        repair_findings: tuple[str, ...] = ()
        prev_spec_hash: str = ""
        validated_spec: VisualSpec | None = None
        attempt_history_list: list[tuple[int, str, tuple[str, ...], str]] = []
        detail_code = "SPEC_REPAIR_EXHAUSTED"
        stagnated = False

        while attempt <= self.max_spec_repairs + 1:
            gen_res = await self.spec_generator.generate_spec(
                problem_data=validated_problem_data,
                requirement=visual_requirement,
                attempt=attempt,
                repair_findings=repair_findings,
            )
            if not gen_res.is_successful or not gen_res.spec:
                attempt_history_list.append(
                    (
                        attempt,
                        "",
                        (gen_res.error_message or "Spec generation failed",),
                        "GENERATION_FAILED",
                    )
                )
                return PipelineStageResult(
                    is_successful=False,
                    status=VisualStatus.FAILED,
                    snapshot_hash=canonical_hash,
                    necessity=g2_res.necessity,
                    is_required=g2_res.is_required,
                    error_code="SPEC_GENERATION_FAILED",
                    failed_stage="G5",
                    gate_id="G5",
                    reason=gen_res.error_message or "Failed to generate visual spec",
                    attempt_history=tuple(attempt_history_list),
                )

            current_spec_hash = gen_res.spec.model_dump_json()

            val_res = self.spec_validator.validate_spec(
                spec=gen_res.spec,
                problem_data=validated_problem_data,
                requirement=visual_requirement,
            )

            if val_res.is_valid and val_res.validated_spec:
                attempt_history_list.append((attempt, current_spec_hash, (), "VALID"))
                validated_spec = val_res.validated_spec
                break

            if attempt > 1 and (
                val_res.findings == repair_findings
                and current_spec_hash == prev_spec_hash
            ):
                # Spec generator made no progress across attempts; break early
                attempt_history_list.append(
                    (attempt, current_spec_hash, val_res.findings, "STAGNATED")
                )
                repair_findings = val_res.findings
                stagnated = True
                detail_code = "SPEC_REPAIR_STAGNATED"
                break

            attempt_history_list.append(
                (attempt, current_spec_hash, val_res.findings, "INVALID")
            )
            repair_findings = val_res.findings
            prev_spec_hash = current_spec_hash
            attempt += 1

        repairs_made = max(0, len(attempt_history_list) - 1)

        if not validated_spec:
            reason_msg = (
                f"Visual spec generator stagnated after {repairs_made} repair attempt(s)"
                if stagnated
                else f"Visual spec validation failed after {repairs_made} repair attempt(s)"
            )
            return PipelineStageResult(
                is_successful=False,
                status=VisualStatus.FAILED,
                snapshot_hash=canonical_hash,
                necessity=g2_res.necessity,
                is_required=g2_res.is_required,
                error_code="SPEC_INVALID",
                detail_code=detail_code,
                failed_stage="G5",
                gate_id="G5",
                reason=reason_msg,
                findings=repair_findings,
                attempt_history=tuple(attempt_history_list),
            )

        return PipelineStageResult(
            is_successful=True,
            status=VisualStatus.SPEC_GENERATED,
            snapshot_hash=canonical_hash,
            necessity=g2_res.necessity,
            is_required=g2_res.is_required,
            problem_data=validated_problem_data,
            requirement=visual_requirement,
            spec=validated_spec,
            attempt_history=tuple(attempt_history_list),
        )

    async def run_full_pipeline(
        self,
        snapshot: FinalQuestionSnapshot,
        policy: VisualPolicy = VisualPolicy.OFF,
        request: TeacherRequest | None = None,
        expected_hash: str | None = None,
        job_id: str = "local_visual_job",
        visual_id: str = "vis_01",
        visual_version: int = 1,
    ) -> PipelineStageResult:
        """Run complete pipeline through G0-G10 (G6 render, G7-G9 verify, G10 persist)."""
        # 1. Run G0-G5
        stage_res = await self.run_pipeline(
            snapshot=snapshot,
            policy=policy,
            request=request,
            expected_hash=expected_hash,
        )
        if (
            not stage_res.is_successful
            or stage_res.status != VisualStatus.SPEC_GENERATED
        ):
            return stage_res

        assert stage_res.problem_data is not None
        assert stage_res.requirement is not None
        assert stage_res.spec is not None

        # 2. Stage G6: Trusted Render
        render_res = await asyncio.to_thread(self.renderer.render, stage_res.spec)
        if not render_res.is_successful or not render_res.output_bytes:
            return PipelineStageResult(
                is_successful=False,
                status=VisualStatus.FAILED,
                snapshot_hash=stage_res.snapshot_hash,
                necessity=stage_res.necessity,
                is_required=stage_res.is_required,
                error_code="RENDER_FAILED",
                detail_code=render_res.detail_code or "RENDER_FAILED",
                failed_stage="G6",
                gate_id="G6",
                reason=render_res.error_message or "Visual rendering failed",
                problem_data=stage_res.problem_data,
                requirement=stage_res.requirement,
                spec=stage_res.spec,
                render_result=render_res,
                attempt_history=stage_res.attempt_history,
            )

        # 3. Stage G7-G9: Verification Checks
        verif_results = self.verifier.verify_output(
            snapshot=snapshot,
            problem_data=stage_res.problem_data,
            requirement=stage_res.requirement,
            spec=stage_res.spec,
            render_result=render_res,
        )

        from app.schemas.stem_visual import VisualVerificationReport

        verif_reports: list[VisualVerificationReport] = []
        for vr in verif_results:
            verif_reports.append(
                VisualVerificationReport(
                    gate_id=vr.gate_id,
                    passed=vr.passed,
                    findings=vr.findings,
                    error_code=vr.error_code,
                    detail_code=vr.detail_code,
                )
            )

        failed_gate = next((r for r in verif_reports if not r.passed), None)
        if failed_gate:
            return PipelineStageResult(
                is_successful=False,
                status=VisualStatus.FAILED,
                snapshot_hash=stage_res.snapshot_hash,
                necessity=stage_res.necessity,
                is_required=stage_res.is_required,
                error_code=failed_gate.error_code or "VERIFICATION_FAILED",
                detail_code=failed_gate.detail_code or "VERIFICATION_FAILED",
                failed_stage=failed_gate.gate_id,
                gate_id=failed_gate.gate_id,
                reason=f"Gate {failed_gate.gate_id} verification failed: {failed_gate.findings}",
                findings=failed_gate.findings,
                problem_data=stage_res.problem_data,
                requirement=stage_res.requirement,
                spec=stage_res.spec,
                render_result=render_res,
                attempt_history=stage_res.attempt_history,
            )

        # 4. Stage G10: Persistent Artifact Storage & REVIEW_REQUIRED Manifest
        stored_res = await self.artifact_store.persist_visual_artifacts(
            job_id=job_id,
            visual_id=visual_id,
            visual_version=visual_version,
            snapshot=snapshot,
            problem_data=stage_res.problem_data,
            requirement=stage_res.requirement,
            spec=stage_res.spec,
            render_result=render_res,
            verification_reports=tuple(verif_reports),
            status=VisualStatus.REVIEW_REQUIRED,
        )

        if not stored_res.is_successful or not stored_res.manifest:
            return PipelineStageResult(
                is_successful=False,
                status=VisualStatus.FAILED,
                snapshot_hash=stage_res.snapshot_hash,
                necessity=stage_res.necessity,
                is_required=stage_res.is_required,
                error_code="STORAGE_FAILED",
                detail_code=stored_res.detail_code or "STORAGE_FAILED",
                failed_stage="G10",
                gate_id="G10",
                reason=stored_res.error_message or "Failed to persist visual artifacts",
                problem_data=stage_res.problem_data,
                requirement=stage_res.requirement,
                spec=stage_res.spec,
                render_result=render_res,
                attempt_history=stage_res.attempt_history,
            )

        return PipelineStageResult(
            is_successful=True,
            status=VisualStatus.REVIEW_REQUIRED,
            snapshot_hash=stage_res.snapshot_hash,
            necessity=stage_res.necessity,
            is_required=stage_res.is_required,
            problem_data=stage_res.problem_data,
            requirement=stage_res.requirement,
            spec=stage_res.spec,
            render_result=render_res,
            manifest=stored_res.manifest,
            attempt_history=stage_res.attempt_history,
        )
