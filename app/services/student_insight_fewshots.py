"""Legacy few-shot helpers.

COGNITIVE examples now live inside `COGNITIVE_SYSTEM_PROMPT`
(student_insight_system_prompts.py). Kept for import compatibility only.
"""

from __future__ import annotations

from app.schemas.student_insight import AIInsightScope


def build_fewshot_block(scope: AIInsightScope) -> str | None:
    """No longer appended to system prompts; always None."""
    return None
