"""AWS S3 adapter for provider-neutral byte storage operations."""

import asyncio
import logging
from threading import Lock
from typing import Any, NoReturn, Protocol, cast
from urllib.parse import urlsplit

import boto3
from botocore.config import Config
from botocore.exceptions import (
    BaseEndpointResolverError,
    BotoCoreError,
    ClientError,
    ConfigNotFound,
    ConfigParseError,
    ConnectionClosedError,
    ConnectTimeoutError,
    EndpointConnectionError,
    EndpointProviderError,
    InvalidChecksumConfigError,
    InvalidConfigError,
    InvalidDefaultsMode,
    InvalidDNSNameError,
    InvalidEndpointConfigurationError,
    InvalidHostLabelError,
    InvalidIMDSEndpointError,
    InvalidIMDSEndpointModeError,
    InvalidProxiesConfigError,
    InvalidRegionError,
    InvalidRetryConfigurationError,
    InvalidS3AddressingStyleError,
    InvalidS3UsEast1RegionalEndpointConfigError,
    NoCredentialsError,
    NoRegionError,
    ParamValidationError,
    PartialCredentialsError,
    ProfileNotFound,
    ReadTimeoutError,
    ServiceNotInRegionError,
    UnknownCredentialError,
    UnknownRegionError,
    UnknownSignatureVersionError,
    UnsupportedOutpostResourceError,
    UnsupportedS3AccesspointConfigurationError,
    UnsupportedS3ArnError,
    UnsupportedS3ConfigurationError,
    UnsupportedSignatureVersionError,
)
from botocore.utils import is_valid_uri

from app.core.config import Settings
from app.core.exceptions import PermanentJobError, RetryableJobError

logger = logging.getLogger(__name__)

_RETRYABLE_HTTP_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
_RETRYABLE_ERROR_CODES = frozenset(
    {
        "BandwidthLimitExceeded",
        "EC2ThrottledException",
        "InternalError",
        "LimitExceededException",
        "PriorRequestNotComplete",
        "ProvisionedThroughputExceededException",
        "RequestLimitExceeded",
        "RequestThrottled",
        "RequestThrottledException",
        "RequestTimeout",
        "RequestTimeoutException",
        "ServiceUnavailable",
        "SlowDown",
        "ThrottledException",
        "Throttling",
        "ThrottlingException",
        "TooManyRequestsException",
        "TransactionInProgressException",
    }
)
_PERMANENT_ERROR_CODES = frozenset(
    {
        "AccessDenied",
        "AccessDeniedException",
        "BadDigest",
        "BucketAlreadyExists",
        "BucketAlreadyOwnedByYou",
        "EntityTooLarge",
        "InvalidAccessKeyId",
        "InvalidBucketName",
        "InvalidBucketState",
        "InvalidDigest",
        "NoSuchBucket",
        "NoSuchKey",
        "SignatureDoesNotMatch",
    }
)
_CONFIGURATION_ERROR_TYPES = (
    BaseEndpointResolverError,
    ConfigNotFound,
    ConfigParseError,
    EndpointProviderError,
    InvalidChecksumConfigError,
    InvalidConfigError,
    InvalidDefaultsMode,
    InvalidDNSNameError,
    InvalidEndpointConfigurationError,
    InvalidHostLabelError,
    InvalidIMDSEndpointError,
    InvalidIMDSEndpointModeError,
    InvalidProxiesConfigError,
    InvalidRegionError,
    InvalidRetryConfigurationError,
    InvalidS3AddressingStyleError,
    InvalidS3UsEast1RegionalEndpointConfigError,
    NoRegionError,
    ParamValidationError,
    ProfileNotFound,
    ServiceNotInRegionError,
    UnknownCredentialError,
    UnknownRegionError,
    UnknownSignatureVersionError,
    UnsupportedOutpostResourceError,
    UnsupportedS3AccesspointConfigurationError,
    UnsupportedS3ArnError,
    UnsupportedS3ConfigurationError,
    UnsupportedSignatureVersionError,
)


class _S3ServiceClient(Protocol):
    def get_object(self, **kwargs: Any) -> dict[str, Any]: ...

    def put_object(self, **kwargs: Any) -> Any: ...


class S3Client:
    """Adapt boto3 S3 operations to the application's storage contract.

    The boto3 client is injected in tests or created once, lazily, on the first
    operation. AWS-specific configuration and error translation stay inside
    this adapter.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        boto_client: _S3ServiceClient | None = None,
    ) -> None:
        self._bucket = settings.aws_s3_bucket
        self._region = _optional_trimmed(settings.aws_region)
        self._endpoint_url = _validate_endpoint_url(settings.aws_s3_endpoint_url)
        self._access_key_id = _optional_trimmed(settings.aws_access_key_id)
        self._secret_access_key = settings.aws_secret_access_key or None
        self._session_token = settings.aws_session_token or None
        credentials_are_partial = bool(self._access_key_id) != bool(
            self._secret_access_key
        )
        token_has_no_key_pair = bool(self._session_token) and not self._access_key_id
        if credentials_are_partial or token_has_no_key_pair:
            raise PermanentJobError(
                "Invalid S3 deployment configuration: AWS access key, secret access "
                "key, and optional session token must be configured as one credential set"
            )

        self._client_config = Config(
            connect_timeout=settings.aws_s3_connect_timeout_seconds,
            read_timeout=settings.aws_s3_read_timeout_seconds,
            retries={
                "mode": "standard",
                "total_max_attempts": settings.aws_s3_max_attempts,
            },
        )
        self._boto_client = boto_client
        self._client_lock = Lock()

    def _get_boto_client(self) -> _S3ServiceClient:
        """Return the injected client or create and cache one SDK client."""
        if self._boto_client is not None:
            return self._boto_client

        with self._client_lock:
            if self._boto_client is None:
                kwargs: dict[str, Any] = {"config": self._client_config}
                if self._region is not None:
                    kwargs["region_name"] = self._region
                if self._endpoint_url is not None:
                    kwargs["endpoint_url"] = self._endpoint_url
                if self._access_key_id is not None:
                    kwargs["aws_access_key_id"] = self._access_key_id
                    kwargs["aws_secret_access_key"] = self._secret_access_key
                    if self._session_token is not None:
                        kwargs["aws_session_token"] = self._session_token

                try:
                    client = boto3.client("s3", **kwargs)
                except ValueError as error:
                    raise PermanentJobError(
                        "Invalid S3 deployment configuration: SDK client "
                        "initialization failed"
                    ) from error
                self._boto_client = cast(_S3ServiceClient, client)

        return self._boto_client

    def _get_bucket_name(self) -> str:
        """Return the configured bucket or fail as a deployment error."""
        bucket = _optional_trimmed(self._bucket)
        if bucket is None:
            raise PermanentJobError(
                "Invalid S3 deployment configuration: AWS S3 bucket is not configured"
            )
        return bucket

    async def put_object_if_absent(
        self, s3_key: str, content: bytes, content_type: str
    ) -> bool:
        """Create immutable bytes conditionally; return false for an existing object."""
        _validate_object_key(s3_key)

        def create() -> bool:
            try:
                self._get_boto_client().put_object(
                    Bucket=self._get_bucket_name(),
                    Key=s3_key,
                    Body=content,
                    ContentType=content_type,
                    IfNoneMatch="*",
                )
                return True
            except ClientError as error:
                if (
                    error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
                    == 412
                ):
                    return False
                _raise_mapped_error(error, s3_key=s3_key)

        return await asyncio.to_thread(create)

    async def get_object(self, s3_key: str) -> bytes:
        """Download an S3 object's bytes without blocking the event loop."""
        _validate_object_key(s3_key)
        bucket = self._get_bucket_name()

        def _sync_get() -> bytes:
            response = self._get_boto_client().get_object(
                Bucket=bucket,
                Key=s3_key,
            )
            body = response["Body"]
            try:
                return cast(bytes, body.read())
            finally:
                body.close()

        try:
            return await asyncio.to_thread(_sync_get)
        except Exception as error:
            _raise_mapped_error(error, s3_key=s3_key)

    async def get_object_if_exists(self, s3_key: str) -> bytes | None:
        """Download object bytes, or None when the key is missing."""
        _validate_object_key(s3_key)
        bucket = self._get_bucket_name()

        def _sync_get() -> bytes:
            response = self._get_boto_client().get_object(
                Bucket=bucket,
                Key=s3_key,
            )
            body = response["Body"]
            try:
                return cast(bytes, body.read())
            finally:
                body.close()

        try:
            return await asyncio.to_thread(_sync_get)
        except ClientError as error:
            details = error.response.get("Error", {})
            code = str(details.get("Code") or "")
            status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"NoSuchKey", "NotFound", "404"} or status == 404:
                return None
            _raise_mapped_error(error, s3_key=s3_key)
        except Exception as error:
            _raise_mapped_error(error, s3_key=s3_key)
        return None

    async def put_bytes(
        self,
        s3_key: str,
        content: bytes,
        content_type: str,
    ) -> None:
        """Upload bytes and a MIME type without blocking the event loop."""
        _validate_object_key(s3_key)
        bucket = self._get_bucket_name()

        def _sync_put() -> None:
            self._get_boto_client().put_object(
                Bucket=bucket,
                Key=s3_key,
                Body=content,
                ContentType=content_type,
            )

        try:
            await asyncio.to_thread(_sync_put)
        except Exception as error:
            _raise_mapped_error(error, s3_key=s3_key)


def _optional_trimmed(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


def _validate_endpoint_url(value: str | None) -> str | None:
    endpoint_url = _optional_trimmed(value)
    if endpoint_url is None:
        return None
    try:
        parsed = urlsplit(endpoint_url)
        host = parsed.hostname
        _ = parsed.port
        endpoint_is_valid = bool(is_valid_uri(endpoint_url))
    except ValueError as error:
        raise PermanentJobError(
            "Invalid S3 deployment configuration: endpoint URL must be an "
            "absolute HTTP(S) URL"
        ) from error
    if parsed.scheme not in {"http", "https"} or host is None or not endpoint_is_valid:
        raise PermanentJobError(
            "Invalid S3 deployment configuration: endpoint URL must be an "
            "absolute HTTP(S) URL"
        )
    return endpoint_url


def _validate_object_key(s3_key: str) -> None:
    if not s3_key or not s3_key.strip():
        raise PermanentJobError("S3 object key must not be empty")


def _log_key(s3_key: str) -> str:
    truncated_key = s3_key[:256]
    suffix = "..." if len(s3_key) > len(truncated_key) else ""
    return f"{ascii(truncated_key)}{suffix}"


def _raise_mapped_error(error: Exception, *, s3_key: str) -> NoReturn:
    if isinstance(error, (PermanentJobError, RetryableJobError)):
        raise error

    if isinstance(error, (NoCredentialsError, PartialCredentialsError)):
        logger.error(
            "s3_client_credentials_error key=%s errorType=%s",
            _log_key(s3_key),
            type(error).__name__,
        )
        raise PermanentJobError("S3 credentials are missing or incomplete") from error

    if isinstance(error, _CONFIGURATION_ERROR_TYPES):
        logger.error(
            "s3_client_configuration_error key=%s errorType=%s",
            _log_key(s3_key),
            type(error).__name__,
        )
        raise PermanentJobError("S3 deployment configuration is invalid") from error

    if isinstance(error, ClientError):
        raise _map_client_error(error, s3_key=s3_key) from error

    if isinstance(
        error,
        (
            EndpointConnectionError,
            ConnectTimeoutError,
            ReadTimeoutError,
            ConnectionClosedError,
            TimeoutError,
            ConnectionError,
        ),
    ):
        logger.warning(
            "s3_client_transport_error key=%s errorType=%s",
            _log_key(s3_key),
            type(error).__name__,
        )
        raise RetryableJobError("S3 transport failed temporarily") from error

    if isinstance(error, BotoCoreError):
        logger.warning(
            "s3_client_botocore_error key=%s errorType=%s",
            _log_key(s3_key),
            type(error).__name__,
        )
        raise RetryableJobError("S3 SDK failed temporarily") from error

    raise error


def _map_client_error(
    error: ClientError,
    *,
    s3_key: str,
) -> PermanentJobError | RetryableJobError:
    details = error.response.get("Error", {})
    metadata = error.response.get("ResponseMetadata", {})
    code = str(details.get("Code") or "Unknown")
    raw_status = metadata.get("HTTPStatusCode")
    status = raw_status if isinstance(raw_status, int) else None

    if code in _RETRYABLE_ERROR_CODES:
        logger.warning(
            "s3_client_retryable_error key=%s code=%s status=%s",
            _log_key(s3_key),
            code,
            status,
        )
        return RetryableJobError(
            f"S3 request failed temporarily (code={code}, status={status})"
        )

    if code in _PERMANENT_ERROR_CODES:
        logger.error(
            "s3_client_permanent_error key=%s code=%s status=%s",
            _log_key(s3_key),
            code,
            status,
        )
        return PermanentJobError(
            f"S3 request cannot succeed (code={code}, status={status})"
        )

    if status in _RETRYABLE_HTTP_STATUS_CODES:
        return RetryableJobError(
            f"S3 request failed temporarily (code={code}, status={status})"
        )

    if status is not None and 400 <= status < 500:
        return PermanentJobError(
            f"S3 request cannot succeed (code={code}, status={status})"
        )

    return PermanentJobError(
        f"Unclassified S3 client error (code={code}, status={status})"
    )
