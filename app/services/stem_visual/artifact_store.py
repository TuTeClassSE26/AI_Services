"""Artifact Store for persisting immutable STEM Visual assets (G10).

Persists problem.json, requirement.json, spec.json, output.svg, verification.json,
and generates the complete VisualResultManifest with cryptographic SHA-256 digests.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from app.schemas.stem_visual import (
    ArtifactRef,
    FinalQuestionSnapshot,
    ProblemData,
    VisualRequirement,
    VisualResultManifest,
    VisualSpec,
    VisualStatus,
    VisualVerificationReport,
)
from app.services.stem_visual_stages import (
    ArtifactStoreProtocol,
    RenderResult,
    StoredArtifactsResult,
)

logger = logging.getLogger(__name__)


def _compute_sha256(data: bytes) -> str:
    """Calculate hex-encoded SHA-256 digest of raw byte content."""
    return hashlib.sha256(data).hexdigest()


class LocalArtifactStore(ArtifactStoreProtocol):
    """File-system based artifact store implementation for local/testing execution."""

    def __init__(self, base_dir: Path | str = "artifacts/stem-visual"):
        self.base_dir = Path(base_dir)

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
        """Persist all intermediate and final artifacts under canonical key structure."""
        try:
            # Canonical key path: stem-visual/{jobId}/{visualId}/v{visualVersion}/
            folder = self.base_dir / str(job_id) / str(visual_id) / f"v{visual_version}"
            manifest_path = folder / "manifest.json"

            # Check immutability contract: if manifest already exists, verify idempotent content hash
            output_bytes = render_result.output_bytes
            output_checksum = _compute_sha256(output_bytes)
            if manifest_path.exists():
                try:
                    existing_manifest_raw = json.loads(
                        manifest_path.read_text(encoding="utf-8")
                    )
                    if not isinstance(existing_manifest_raw, dict):
                        raise ValueError("Existing manifest is not a JSON object")
                    existing_output_hash = existing_manifest_raw.get(
                        "outputHash"
                    ) or existing_manifest_raw.get("output_hash")
                    if existing_output_hash != output_checksum:
                        return StoredArtifactsResult(
                            is_successful=False,
                            error_message=(
                                f"Immutable artifact conflict: visual version v{visual_version} "
                                f"already exists with different output hash ({existing_output_hash} vs {output_checksum})"
                            ),
                            detail_code="ARTIFACT_VERSION_CONFLICT",
                        )
                except (
                    OSError,
                    UnicodeError,
                    json.JSONDecodeError,
                    ValueError,
                ) as error:
                    logger.warning(
                        "Existing visual manifest cannot be verified job_id=%s visual_id=%s version=%s error=%s",
                        job_id,
                        visual_id,
                        visual_version,
                        error,
                    )
                    return StoredArtifactsResult(
                        is_successful=False,
                        error_message="Existing visual manifest cannot be verified",
                        detail_code="ARTIFACT_VERSION_CONFLICT",
                    )

            folder.mkdir(parents=True, exist_ok=True)

            # 1. Problem Data
            problem_bytes = problem_data.model_dump_json(by_alias=True).encode("utf-8")
            problem_path = folder / "problem.json"
            problem_path.write_bytes(problem_bytes)
            problem_ref = ArtifactRef(
                object_key=str(problem_path.as_posix()),
                mime_type="application/json",
                checksum_sha256=_compute_sha256(problem_bytes),
            )

            # 2. Visual Requirement
            req_bytes = requirement.model_dump_json(by_alias=True).encode("utf-8")
            req_path = folder / "requirement.json"
            req_path.write_bytes(req_bytes)
            requirement_ref = ArtifactRef(
                object_key=str(req_path.as_posix()),
                mime_type="application/json",
                checksum_sha256=_compute_sha256(req_bytes),
            )

            # 3. Visual Spec
            spec_bytes = spec.model_dump_json(by_alias=True).encode("utf-8")
            spec_path = folder / "spec.json"
            spec_path.write_bytes(spec_bytes)
            spec_ref = ArtifactRef(
                object_key=str(spec_path.as_posix()),
                mime_type="application/json",
                checksum_sha256=_compute_sha256(spec_bytes),
            )

            # 4. Render Output (SVG)
            output_bytes = render_result.output_bytes
            output_path = folder / "output.svg"
            output_path.write_bytes(output_bytes)
            output_ref = ArtifactRef(
                object_key=str(output_path.as_posix()),
                mime_type=render_result.mime_type,
                checksum_sha256=_compute_sha256(output_bytes),
                dimensions=(int(render_result.width), int(render_result.height)),
            )

            # 5. Verification Reports
            verif_list: list[dict[str, Any]] = [
                r.model_dump(by_alias=True) for r in verification_reports
            ]
            verif_bytes = json.dumps(verif_list, ensure_ascii=False, indent=2).encode(
                "utf-8"
            )
            verif_path = folder / "verification.json"
            verif_path.write_bytes(verif_bytes)

            # 6. Compose Final Manifest
            manifest = VisualResultManifest(
                visual_id=visual_id,
                visual_version=visual_version,
                question_id=snapshot.backend_question_id,
                question_version=snapshot.question_version,
                problem_version=problem_data.problem_version,
                question_snapshot_hash=snapshot.snapshot_hash,
                input_hash=spec_ref.checksum_sha256,
                output_hash=output_ref.checksum_sha256,
                status=status,
                problem_ref=problem_ref,
                requirement_ref=requirement_ref,
                spec_ref=spec_ref,
                output_ref=output_ref,
                verification_reports=verification_reports,
            )

            # Write manifest.json
            manifest_bytes = manifest.model_dump_json(by_alias=True, indent=2).encode(
                "utf-8"
            )
            manifest_path = folder / "manifest.json"
            manifest_path.write_bytes(manifest_bytes)

            return StoredArtifactsResult(
                is_successful=True,
                manifest=manifest,
            )
        except Exception as ex:
            logger.exception(
                "Visual artifact persistence failed job_id=%s visual_id=%s version=%s",
                job_id,
                visual_id,
                visual_version,
            )
            return StoredArtifactsResult(
                is_successful=False,
                error_message=f"Failed to persist visual artifacts: {ex}",
                detail_code="STORAGE_PERSISTENCE_FAILED",
            )
