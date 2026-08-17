"""Application-specific exception types."""


class AIServiceError(Exception):
    """Base exception for expected AI Services failures."""


class ExternalServiceError(AIServiceError):
    """Raised when an external provider cannot complete a request."""


class JobValidationError(AIServiceError):
    """Raised when an asynchronous job payload is invalid."""
