"""Unit tests for configuration loading and validation."""

from pathlib import Path

import pytest
import yaml
from app.core.config import Settings


def test_settings_default_essay_grading_values() -> None:
    """Verify that Settings loads with expected default caps and thresholds."""
    settings = Settings()

    # Cost caps
    assert settings.essay_max_llm_calls_per_submission == 2
    assert settings.essay_max_tokens_pipeline_b == 3000
    assert settings.essay_max_tokens_pipeline_c == 1500
    assert settings.essay_llm_circuit_breaker_enabled is True
    assert settings.essay_llm_rate_limit_fallback_review is True

    # Eval thresholds
    assert settings.essay_eval_retrieval_recall_at_5_min == 0.85
    assert settings.essay_eval_method_coverage_min == 0.80
    assert settings.essay_eval_score_mae_max == 0.25
    assert settings.essay_eval_severe_overgrading_max == 0.03
    assert settings.essay_eval_severe_undergrading_max == 0.03

    # Embedding & DB defaults
    assert settings.embedding_model == "voyage-4"
    assert settings.embedding_version == "embed-v1"
    assert settings.embedding_dimension == 1024
    assert settings.essay_audit_retention_days == 90

    # Queues
    assert settings.rabbitmq_essay_reference_queue == "ai.essay-reference.v1"
    assert settings.rabbitmq_essay_grading_queue == "ai.essay-grading.v1"
    assert settings.rabbitmq_essay_dead_letter_queue == "ai.essay.dead-letter.v1"


def test_retrieval_yaml_configuration_validity() -> None:
    """Verify that config/retrieval.yaml contains required weights and budget knobs."""
    config_path = Path("config/retrieval.yaml")
    assert config_path.exists(), "config/retrieval.yaml must exist"

    with config_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    # hybrid_scoring checks
    assert "hybrid_scoring" in data
    hs = data["hybrid_scoring"]
    assert "metadata_weight" in hs
    assert "lexical_weight" in hs
    assert "vector_weight" in hs
    assert "source_quality_weight" in hs
    assert "method_diversity_weight" in hs
    assert "duplicate_penalty_weight" in hs

    # context_budget checks
    assert "context_budget" in data
    cb = data["context_budget"]
    assert cb["max_tokens"] == 2500
    assert cb["method_ratio"] + cb["worked_example_ratio"] + cb[
        "common_error_ratio"
    ] == pytest.approx(1.0)

    # metadata_filter checks
    assert "metadata_filter" in data
    mf = data["metadata_filter"]
    assert mf["soft_fallback_confidence_threshold"] == 0.80
    assert mf["fallback_order"] == ["problem_type", "topic", "chapter", "subject"]
