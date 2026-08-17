"""Shared Pydantic models."""

from pydantic import BaseModel, ConfigDict


def to_camel(value: str) -> str:
    """Convert snake_case field names to lower camelCase aliases."""
    first, *rest = value.split("_")
    return first + "".join(word.capitalize() for word in rest)


class APIModel(BaseModel):
    """Base contract compatible with .NET-style camelCase payloads."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class HealthResponse(APIModel):
    status: str
    service: str


class ErrorResponse(APIModel):
    code: str
    message: str
