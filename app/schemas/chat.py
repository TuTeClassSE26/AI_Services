"""Chat API request and response contracts."""

from enum import StrEnum

from pydantic import Field

from app.schemas.common import APIModel


class ChatRole(StrEnum):
    """Roles accepted in the conversation message contract."""

    USER = "user"
    ASSISTANT = "assistant"


class ChatMessage(APIModel):
    """One authored conversation turn with its role and text."""

    role: ChatRole
    content: str = Field(min_length=1)


class ChatRequest(APIModel):
    """Conversation history and context submitted to the assistant."""

    message: str = Field(min_length=1)
    history: list[ChatMessage] = Field(default_factory=list)


class ChatResponse(APIModel):
    """Assistant reply and retrieval references returned to the caller."""

    answer: str
