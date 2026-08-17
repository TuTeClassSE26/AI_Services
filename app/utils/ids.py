"""Identifier helpers."""

from uuid import UUID, uuid4


def new_id() -> UUID:
    """Create a random UUID for internal records."""
    return uuid4()
