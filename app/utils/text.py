"""Text normalization helpers."""


def normalize_whitespace(value: str) -> str:
    """Collapse repeated whitespace while preserving word order."""
    return " ".join(value.split())
