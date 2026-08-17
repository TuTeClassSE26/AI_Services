"""Chat API request and response contracts."""

from enum import StrEnum

from pydantic import Field

from app.schemas.common import APIModel


class ChatRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class ChatMessage(APIModel):
    role: ChatRole
    content: str = Field(min_length=1)


class ChatRequest(APIModel):
    message: str = Field(min_length=1)
    history: list[ChatMessage] = Field(default_factory=list)


class ChatResponse(APIModel):
    answer: str
