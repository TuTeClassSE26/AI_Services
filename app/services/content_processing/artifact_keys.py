"""Deterministic S3 keys for content-processing artifacts.

Prefix is ``content/{jobId}/...``. Originals uploaded by Backend keep their
own keys and are never rewritten here.
"""

from uuid import UUID

from app.schemas.content_processing import AttachmentRole

DEFAULT_ARTIFACT_PREFIX = "content"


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


def build_processed_key(
    job_id: UUID,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the idempotent processed-content JSON key."""
    return f"{_job_prefix(job_id, artifact_prefix)}/processed.json"


def build_teacher_reference_key(
    job_id: UUID,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the idempotent teacher-reference JSON key."""
    return f"{_job_prefix(job_id, artifact_prefix)}/teacher-reference.json"


def build_crop_key(
    job_id: UUID,
    role: AttachmentRole | str,
    attachment_id: UUID,
    diagram_id: str,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the PNG key for one diagram crop."""
    safe_id = _safe_basename(diagram_id)
    return (
        f"{_attachment_prefix(job_id, role, attachment_id, artifact_prefix)}"
        f"/crops/{safe_id}.png"
    )


def build_figure_key(
    job_id: UUID,
    role: AttachmentRole | str,
    attachment_id: UUID,
    filename: str,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
) -> str:
    """Return the key for one Mathpix-extracted figure."""
    safe_name = _safe_basename(filename)
    return (
        f"{_attachment_prefix(job_id, role, attachment_id, artifact_prefix)}"
        f"/figures/{safe_name}"
    )


def _attachment_prefix(
    job_id: UUID,
    role: AttachmentRole | str,
    attachment_id: UUID,
    artifact_prefix: str,
) -> str:
    role_value = role.value if isinstance(role, AttachmentRole) else str(role).strip()
    if role_value not in {AttachmentRole.STUDENT.value, AttachmentRole.TEACHER.value}:
        raise ValueError("role must be student or teacher")
    return f"{_job_prefix(job_id, artifact_prefix)}/{role_value}/{attachment_id}"


def _job_prefix(job_id: UUID, artifact_prefix: str) -> str:
    return f"{validate_artifact_prefix(artifact_prefix)}/{job_id}"


def _safe_basename(name: str) -> str:
    safe = name.strip().replace("\\", "/").rsplit("/", 1)[-1]
    if not safe or safe in {".", ".."}:
        raise ValueError("filename must be a non-empty basename")
    return safe
