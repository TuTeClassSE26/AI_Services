"""Debug HTTP surface for content processing. Not a production Frontend API.

Enabled only when ``CONTENT_PROCESSING_DEBUG=true``. Production teachers trigger
the worker through Backend → RabbitMQ. See ``docs/CONTENT_PROCESSING.md``.
"""

from html import escape
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse

from app.core.config import Settings, get_settings
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.pipelines.content_processing_pipeline import ContentProcessingPipeline
from app.schemas.content_processing import ContentProcessRequested, ProcessedContent
from app.workers.composition import build_content_processing_pipeline

router = APIRouter()


def _require_debug(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Settings:
    """Return settings when the debug flag is on; otherwise 404."""
    if not settings.content_processing_debug:
        raise HTTPException(status_code=404, detail="Not found")
    return settings


DebugSettings = Annotated[Settings, Depends(_require_debug)]


def _pipeline(settings: Settings) -> ContentProcessingPipeline:
    return build_content_processing_pipeline(settings)


@router.post("/jobs", response_model=ProcessedContent)
async def run_content_processing_job(
    payload: ContentProcessRequested,
    settings: DebugSettings,
) -> ProcessedContent:
    """Run the same pipeline as the worker, in-process, for local testing."""
    pipeline = _pipeline(settings)
    try:
        outcome = await pipeline.run(payload)
    except PermanentJobError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except RetryableJobError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return outcome.processed


@router.get("/jobs/{job_id}", response_model=ProcessedContent)
async def get_processed_content(
    job_id: UUID,
    settings: DebugSettings,
) -> ProcessedContent:
    """Load ``content/{jobId}/processed.json`` from object storage."""
    pipeline = _pipeline(settings)
    processed = await pipeline.load_processed(job_id)
    if processed is None:
        raise HTTPException(status_code=404, detail="processed.json not found")
    return processed


@router.get("/viewer", response_class=HTMLResponse)
async def content_processing_viewer(
    settings: DebugSettings,
    job_id: UUID | None = None,
) -> HTMLResponse:
    """Minimal HTML page so grading can inspect processed.json without Backend."""
    body = ""
    if job_id is not None:
        pipeline = _pipeline(settings)
        processed = await pipeline.load_processed(job_id)
        if processed is None:
            body = (
                f"<p>Không tìm thấy processed.json cho job "
                f"<code>{escape(str(job_id))}</code>.</p>"
            )
        else:
            pretty = escape(processed.model_dump_json(by_alias=True, indent=2))
            body = f"<h2>job {escape(str(job_id))}</h2><pre>{pretty}</pre>"
    html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8"/>
  <title>Content Processing Viewer</title>
  <style>
    body {{ font-family: sans-serif; margin: 1.5rem; max-width: 960px; }}
    pre {{ background: #111; color: #eee; padding: 1rem; overflow: auto; }}
    code {{ background: #eee; padding: 0.1rem 0.3rem; }}
  </style>
</head>
<body>
  <h1>Content Processing (debug)</h1>
  <p>Không phải API Frontend. Production: Backend → RabbitMQ
  <code>content.process.requested.v1</code>.</p>
  <form method="get">
    <label>jobId
      <input name="job_id" value="{escape(str(job_id) if job_id else '')}" size="40"/>
    </label>
    <button type="submit">Xem processed.json</button>
  </form>
  {body}
</body>
</html>
"""
    return HTMLResponse(html)
