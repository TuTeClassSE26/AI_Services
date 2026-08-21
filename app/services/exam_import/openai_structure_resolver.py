"""OpenAI-specific adapter for exam import structure resolver.

Maintained for backward compatibility. Inherits from ``LLMStructureResolver``.
"""

from app.clients.openai_client import OpenAIClient
from app.services.exam_import.llm_structure_resolver import (
    ExtractedQuestionItem,
    ExtractedQuestionsResponse,
    LLMStructureResolver,
)


class OpenAIStructureResolver(LLMStructureResolver):
    """Resolves exam document blocks into structured questions using OpenAI.

    Alias and wrapper over ``LLMStructureResolver`` using an ``OpenAIClient``.
    """

    def __init__(self, client: OpenAIClient, model_name: str | None = None) -> None:
        super().__init__(client=client, model_name=model_name)


__all__ = [
    "ExtractedQuestionItem",
    "ExtractedQuestionsResponse",
    "LLMStructureResolver",
    "OpenAIStructureResolver",
]
