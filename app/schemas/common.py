"""Shared Pydantic models."""

from typing import Any

from pydantic import BaseModel, ConfigDict


def to_camel(value: str) -> str:
    """Convert snake_case field names to lower camelCase aliases."""
    first, *rest = value.split("_")
    return first + "".join(word.capitalize() for word in rest)


class APIModel(BaseModel):
    """Base contract compatible with .NET-style camelCase payloads.

    - Accepts both snake_case and camelCase on **input** (populate_by_name=True).
    - Always serializes to **camelCase** on **output** (by_alias=True default).
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    def model_dump(self, **kwargs: Any) -> dict[str, Any]:
        """Serialize to dict with camelCase keys by default."""
        kwargs.setdefault("by_alias", True)
        return super().model_dump(**kwargs)

    def model_dump_json(self, **kwargs: Any) -> str:
        """Serialize to JSON string with camelCase keys by default."""
        kwargs.setdefault("by_alias", True)
        return super().model_dump_json(**kwargs)


class HealthResponse(APIModel):
    """Process readiness information returned by the health endpoint."""

    status: str
    service: str


class ErrorResponse(APIModel):
    """Sanitized error description exposed at an API boundary."""

    code: str
    message: str
