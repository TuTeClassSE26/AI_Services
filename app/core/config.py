"""Environment-based application settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration loaded from environment variables or a local .env file."""

    app_env: str = "development"
    app_name: str = "tuteclass-ai-services"

    openai_api_key: str | None = None
    openai_chat_model: str = "gpt-4o-mini"
    # Assignment generation and figure work in question edit. Rubric drafting,
    # exam import, non-figure question edit, and essay grading keep openai_chat_model.
    openai_assignment_chat_model: str = "gpt-5.4-mini"
    openai_embedding_model: str | None = None
    # Optional override for reasoning models (gpt-5*, o-series). Leave empty to auto-pick
    # a value compatible with OPENAI_CHAT_MODEL (e.g. minimal vs none).
    openai_reasoning_effort: str | None = None

    azure_document_intelligence_endpoint: str | None = None
    azure_document_intelligence_api_key: str | None = None

    mathpix_app_id: str | None = None
    mathpix_app_key: str | None = None
    mathpix_api_url: str = "https://api.mathpix.com"
    mathpix_timeout_seconds: float = Field(default=120.0, gt=0)
    mathpix_poll_interval_seconds: float = Field(default=2.0, gt=0)
    # Vendor price per successful call, billed to the teacher as AI credits.
    # Check against the Mathpix plan in use; 0 disables billing for that call type.
    mathpix_image_cost_usd: float = Field(default=0.002, ge=0)
    mathpix_pdf_page_cost_usd: float = Field(default=0.005, ge=0)

    exam_import_pipeline_mode: Literal["real", "fake"] = "real"
    exam_import_ocr_provider: Literal["mathpix", "azure"] = "mathpix"
    exam_import_llm_allow_answer_extraction: bool = False

    aws_access_key_id: str | None = None
    aws_secret_access_key: str | None = None
    aws_session_token: str | None = None
    aws_region: str | None = None
    aws_s3_bucket: str | None = None
    aws_s3_endpoint_url: str | None = None
    aws_s3_connect_timeout_seconds: float = Field(default=5.0, gt=0)
    aws_s3_read_timeout_seconds: float = Field(default=30.0, gt=0)
    aws_s3_max_attempts: int = Field(default=3, ge=1)

    exam_import_artifact_prefix: str = Field(default="imports", min_length=1)
    content_processing_artifact_prefix: str = Field(default="content", min_length=1)
    content_processing_debug: bool = False
    content_processing_max_concurrency: int = Field(default=3, ge=1)
    content_processing_crop_padding_px: int = Field(default=12, ge=0)

    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    rabbitmq_command_exchange: str = "tuteclass.ai.commands"
    rabbitmq_event_exchange: str = "tuteclass.ai.events"
    rabbitmq_retry_exchange: str = "tuteclass.ai.retry"
    rabbitmq_dead_letter_exchange: str = "tuteclass.ai.dead-letter"
    rabbitmq_exam_import_queue: str = "ai.exam-import.v1"
    rabbitmq_exam_import_retry_queue: str = "ai.exam-import.retry.v1"
    rabbitmq_content_process_queue: str = "ai.content-process.v1"
    rabbitmq_content_process_retry_queue: str = "ai.content-process.retry.v1"
    rabbitmq_question_edit_queue: str = "ai.question-edit.v1"
    rabbitmq_question_edit_retry_queue: str = "ai.question-edit.retry.v1"
    rabbitmq_document_preview_queue: str = "ai.document-preview.v1"
    rabbitmq_document_preview_retry_queue: str = "ai.document-preview.retry.v1"
    rabbitmq_dead_letter_queue: str = "ai.dead-letter.v1"
    rabbitmq_prefetch_count: int = Field(default=1, ge=1)
    rabbitmq_retry_delay_ms: int = Field(default=30_000, ge=1_000)
    rabbitmq_max_retries: int = Field(default=2, ge=0)

    backend_internal_base_url: str = "http://localhost:5000"
    backend_internal_api_key: str | None = None

    exam_import_docx_max_source_bytes: int = Field(
        default=5 * 1024 * 1024,
        ge=1,
    )
    exam_import_docx_max_document_xml_bytes: int = Field(
        default=4 * 1024 * 1024,
        ge=1,
    )
    exam_import_pix2tex_timeout_seconds: float = Field(default=30.0, gt=0)
    exam_import_pix2tex_max_image_bytes: int = Field(
        default=4 * 1024 * 1024,
        ge=1,
    )
    exam_import_omml_azure_min_score: float = Field(default=0.45, ge=0, le=1)
    exam_import_omml_azure_margin: float = Field(default=0.12, ge=0, le=1)
    exam_import_formula_conf_high: float = Field(default=0.85, ge=0, le=1)
    exam_import_formula_conf_low: float = Field(default=0.50, ge=0, le=1)
    exam_import_formula_similar: float = Field(default=0.85, ge=0, le=1)
    exam_import_keep_formula_crops: bool = Field(
        default=False,
        description=(
            "When true, upload formula_*.png under imports/{jobId}/crops/. "
            "Default false: only fig_/table_ crops are persisted (Math-like)."
        ),
    )
    openai_timeout_seconds: float = Field(default=180.0, gt=0)
    azure_document_intelligence_timeout_seconds: float = Field(default=60.0, gt=0)

    # PostgreSQL with pgvector for Knowledge Base & Reference RAG
    # Default points to backend compose pgvector service on localhost:5434
    postgres_dsn: str = "postgresql://postgres:postgres@localhost:5434/tuteclass"
    voyage_api_key: str | None = None
    embedding_model: str = "voyage-4"
    embedding_version: str = "embed-v1"
    embedding_dimension: int = Field(default=1024, ge=1)
    embedding_batch_size: int = Field(default=32, ge=1)
    embedding_max_concurrency: int = Field(default=2, ge=1)
    # Pause between embedding batches. Voyage free tier (no payment method) is
    # limited to 3 RPM/10K TPM and needs ~20s; paid tier is fine with ~0.2s.
    embedding_inter_batch_delay_seconds: float = Field(default=0.2, ge=0)
    allow_mock_embedding: bool = False
    knowledge_base_auto_sync_on_startup: bool = True
    knowledge_base_force_reindex: bool = False

    # Essay Grading Pipeline Cost Guardrails
    essay_max_llm_calls_per_submission: int = Field(default=2, ge=1)
    essay_max_tokens_pipeline_b: int = Field(default=3000, ge=100)
    essay_max_tokens_pipeline_c: int = Field(default=1500, ge=100)
    essay_llm_circuit_breaker_enabled: bool = True
    essay_llm_rate_limit_fallback_review: bool = True

    # Essay Grading Evaluation & Release Thresholds
    essay_eval_retrieval_recall_at_5_min: float = Field(default=0.85, ge=0.0, le=1.0)
    essay_eval_method_coverage_min: float = Field(default=0.80, ge=0.0, le=1.0)
    essay_eval_score_mae_max: float = Field(default=0.25, ge=0.0)
    essay_eval_severe_overgrading_max: float = Field(default=0.03, ge=0.0, le=1.0)
    essay_eval_severe_undergrading_max: float = Field(default=0.03, ge=0.0, le=1.0)

    # RAG Direct Reuse Threshold (Bypass LLM call only on near-exact match)
    rag_rubric_bypass_similarity_threshold: float = Field(default=0.95, ge=0.0, le=1.0)
    use_openai_batch_for_rubrics: bool = Field(
        default=True,
        description="When true, use 50% discounted OpenAI Batch API for batch rubric generation",
    )

    # Governance & Audit Retention
    essay_audit_retention_days: int = Field(default=90, ge=1)

    # RabbitMQ Essay Grading Queues
    rabbitmq_essay_reference_queue: str = "ai.essay-reference.v1"
    rabbitmq_essay_grading_queue: str = "ai.essay-grading.v1"
    rabbitmq_essay_grading_retry_queue: str = "ai.essay-grading.retry.v1"
    rabbitmq_essay_dead_letter_queue: str = "ai.essay.dead-letter.v1"

    assignment_generation_max_questions: int = Field(default=20, ge=1)
    assignment_generation_max_retries_per_question: int = Field(default=2, ge=0)
    assignment_generation_concurrency: int = Field(default=3, ge=1)
    assignment_generation_include_solution: bool = True
    # Write a grading rubric for every generated essay. Off: only the final answer is
    # produced and the teacher asks for rubrics in the editor ("Tạo Barem AI").
    assignment_generation_include_rubric: bool = False
    # SymPy/rule checker — off by default; prefer LLM independent verify.
    assignment_generation_enable_checker: bool = False
    assignment_generation_enable_llm_verifier: bool = True
    # Local JSON dump of LLM turns + final questions (worker/API disk; no FE).
    assignment_generation_debug: bool = False
    assignment_generation_debug_dir: str = "debug/assignment_generation"
    # Student assessment insight calls → JSON files under debug/ (viewer UI, no DB).
    student_assessment_debug: bool = True
    student_assessment_debug_dir: str = "debug/student_assessment"
    # Every AI provider call → one JSON file, shown at /api/v1/ai-logs/viewer.
    # Off by default: the files hold prompts and student answers.
    ai_call_log_enabled: bool = False
    ai_call_log_dir: str = "debug/ai_calls"
    # Asked for by the log viewer. In production, empty means the viewer is off.
    ai_log_viewer_password: str = ""
    # Delete AI log files older than this many days; 0 keeps everything.
    ai_log_retention_days: int = Field(default=0, ge=0)
    rabbitmq_assignment_generation_queue: str = "ai.assignment-generation.v1"
    rabbitmq_assignment_generation_retry_queue: str = (
        "ai.assignment-generation.retry.v1"
    )
    rabbitmq_visual_generate_queue: str = "ai.visual-generate.v1"
    stem_visual_v2_enabled: bool = True
    # Let an LLM restate unfamiliar plane-geometry texts in the construction grammar
    # (guarded: no new points or numbers; the deterministic solver still draws).
    stem_visual_llm_rewrite_enabled: bool = True
    stem_visual_storage_profile: str = "stem-private-v1"
    stem_visual_renderer_image: str = ""
    stem_visual_renderer_version: str = "1"
    stem_visual_config_version: str = "1"
    rabbitmq_visual_generate_retry_queue: str = "ai.visual-generate.retry.v1"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return one cached Settings instance per process."""
    return Settings()
