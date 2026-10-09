"""Application-specific exception types."""


class AIServiceError(Exception):
    """Base exception for expected AI Services failures."""


class ExternalServiceError(AIServiceError):
    """Raised when an external provider cannot complete a request."""


class JobValidationError(AIServiceError):
    """Raised when an asynchronous job payload is invalid."""


class PermanentJobError(AIServiceError):
    """Raised when retrying a job cannot make it succeed."""


class RetryableJobError(AIServiceError):
    """Raised when a transient dependency failure may succeed after retrying."""


PermanentJobError = PermanentJobError
RetryableJobError = RetryableJobError
JobValidationError = JobValidationError
ExternalServiceError = ExternalServiceError


class GradingConfigurationError(AIServiceError, RuntimeError):
    """Raised when essay grading dependencies are unavailable."""


class GradingValidationError(PermanentJobError, ValueError):
    """Raised when grading allocations or rubric invariants are invalid."""
