"""Build deterministic, provider-neutral exam import artifact keys."""

from uuid import UUID

DEFAULT_ARTIFACT_PREFIX = "imports"


def validate_artifact_prefix(prefix: str) -> str:
    """Return a valid artifact prefix without silently changing it."""
    invalid_segment = any(segment in {"", ".", ".."} for segment in prefix.split("/"))
    has_control_character = any(ord(character) < 32 for character in prefix)
    if (
        not prefix
        or prefix != prefix.strip()
        or prefix.startswith("/")
        or prefix.endswith("/")
        or "\\" in prefix
        or invalid_segment
        or has_control_character
    ):
        raise ValueError(
            "artifact prefix must be a non-empty, relative object-key prefix"
        )
    return prefix


def build_preview_key(
    job_id: UUID,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the idempotent canonical-preview key for an import job."""
    return f"{_build_job_prefix(job_id, artifact_prefix)}/preview.pdf"


def build_page_image_key(
    job_id: UUID,
    page_number: int,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the idempotent PNG key for one 1-based preview page."""
    if page_number < 1:
        raise ValueError("page_number must be at least 1")
    return f"{_build_job_prefix(job_id, artifact_prefix)}/pages/{page_number:04d}.png"


def build_result_key(
    job_id: UUID,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the idempotent structured-result key for an import job."""
    return f"{_build_job_prefix(job_id, artifact_prefix)}/result.json"


def build_gpt_structure_batch_key(
    job_id: UUID,
    fingerprint: str,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the idempotent GPT structure-batch checkpoint key."""
    safe = fingerprint.strip().lower()
    if not safe or any(ch not in "0123456789abcdef" for ch in safe):
        raise ValueError("fingerprint must be a non-empty hex digest")
    return f"{_build_job_prefix(job_id, artifact_prefix)}/gpt-structure/{safe}.json"


def build_mathpix_mmd_key(
    job_id: UUID,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the idempotent Mathpix MMD artifact key."""
    return f"{_build_job_prefix(job_id, artifact_prefix)}/mathpix/result.mmd"


def build_mathpix_lines_key(
    job_id: UUID,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the idempotent Mathpix lines.json artifact key."""
    return f"{_build_job_prefix(job_id, artifact_prefix)}/mathpix/lines.json"


def build_mathpix_zip_key(
    job_id: UUID,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the idempotent Mathpix mmd.zip artifact key."""
    return f"{_build_job_prefix(job_id, artifact_prefix)}/mathpix/result.mmd.zip"


def build_figure_key(
    job_id: UUID,
    filename: str,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the idempotent figure key under figures/ (Mathpix zip images)."""
    safe_name = filename.strip().replace("\\", "/").rsplit("/", 1)[-1]
    if not safe_name or safe_name in {".", ".."}:
        raise ValueError("figure filename must be a non-empty basename")
    return f"{_build_job_prefix(job_id, artifact_prefix)}/figures/{safe_name}"


def build_crop_key(
    job_id: UUID,
    filename: str,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the idempotent key for one Math-style media crop PNG."""
    safe_name = filename.strip().replace("\\", "/").split("/")[-1]
    if not safe_name or safe_name in {".", ".."} or "/" in safe_name:
        raise ValueError("crop filename must be a non-empty basename")
    return f"{_build_job_prefix(job_id, artifact_prefix)}/crops/{safe_name}"


def _build_job_prefix(job_id: UUID, artifact_prefix: str) -> str:
    return f"{validate_artifact_prefix(artifact_prefix)}/{job_id}"
