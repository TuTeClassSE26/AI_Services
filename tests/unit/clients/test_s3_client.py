"""Unit tests for S3Client boto3 adapter and error mapping."""

import logging
from io import BytesIO
from unittest.mock import MagicMock, patch

import pytest
from app.clients.s3_client import S3Client
from app.core.config import Settings
from app.core.exceptions import PermanentJobError, RetryableJobError
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    ConnectionClosedError,
    ConnectTimeoutError,
    EndpointConnectionError,
    InvalidS3UsEast1RegionalEndpointConfigError,
    NoCredentialsError,
    NoRegionError,
    ParamValidationError,
    PartialCredentialsError,
    ReadTimeoutError,
    UnknownCredentialError,
    UnsupportedS3ConfigurationError,
)


def _make_settings(
    bucket: str | None = "test-bucket",
    region: str | None = "ap-southeast-1",
    access_key: str | None = "test-key",
    secret_key: str | None = "test-secret",
    session_token: str | None = None,
    endpoint_url: str | None = None,
    connect_timeout: float = 5.0,
    read_timeout: float = 30.0,
    max_attempts: int = 3,
) -> Settings:
    return Settings(
        _env_file=None,
        aws_s3_bucket=bucket,
        aws_region=region,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        aws_session_token=session_token,
        aws_s3_endpoint_url=endpoint_url,
        aws_s3_connect_timeout_seconds=connect_timeout,
        aws_s3_read_timeout_seconds=read_timeout,
        aws_s3_max_attempts=max_attempts,
    )


def _make_client_error(code: str, status_code: int = 400) -> ClientError:
    return ClientError(
        error_response={
            "Error": {"Code": code, "Message": f"Test S3 error {code}"},
            "ResponseMetadata": {"HTTPStatusCode": status_code},
        },
        operation_name="PutObject",
    )


@pytest.mark.asyncio
async def test_put_bytes_success_calls_boto3_put_object() -> None:
    mock_boto = MagicMock()
    settings = _make_settings(bucket="my-exam-bucket")
    client = S3Client(settings, boto_client=mock_boto)

    s3_key = "imports/job-123/preview.pdf"
    content = b"%PDF-1.4 content"
    content_type = "application/pdf"

    await client.put_bytes(s3_key, content, content_type)

    mock_boto.put_object.assert_called_once_with(
        Bucket="my-exam-bucket",
        Key=s3_key,
        Body=content,
        ContentType=content_type,
    )


@pytest.mark.asyncio
async def test_get_object_success_calls_boto3_get_object() -> None:
    mock_boto = MagicMock()
    body = BytesIO(b"downloaded-bytes")
    mock_boto.get_object.return_value = {"Body": body}
    settings = _make_settings(bucket="my-exam-bucket")
    client = S3Client(settings, boto_client=mock_boto)

    s3_key = "imports/job-123/source.pdf"
    result = await client.get_object(s3_key)

    assert result == b"downloaded-bytes"
    mock_boto.get_object.assert_called_once_with(
        Bucket="my-exam-bucket",
        Key=s3_key,
    )
    assert body.closed


@pytest.mark.asyncio
async def test_get_object_if_exists_returns_none_for_missing_key() -> None:
    mock_boto = MagicMock()
    mock_boto.get_object.side_effect = _make_client_error("NoSuchKey", 404)
    client = S3Client(_make_settings(), boto_client=mock_boto)

    result = await client.get_object_if_exists("imports/job-123/figures/missing.png")

    assert result is None


@pytest.mark.asyncio
async def test_unconfigured_bucket_raises_permanent_job_error() -> None:
    mock_boto = MagicMock()
    settings = _make_settings(bucket=None)
    client = S3Client(settings, boto_client=mock_boto)

    with pytest.raises(PermanentJobError, match="bucket is not configured"):
        await client.put_bytes("imports/job/test.pdf", b"data", "application/pdf")

    mock_boto.put_object.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid_key", ["", "   "])
async def test_empty_key_raises_permanent_job_error(invalid_key: str) -> None:
    mock_boto = MagicMock()
    client = S3Client(_make_settings(), boto_client=mock_boto)

    with pytest.raises(PermanentJobError, match="object key must not be empty"):
        await client.put_bytes(invalid_key, b"data", "application/pdf")

    mock_boto.put_object.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "network_error",
    [
        EndpointConnectionError(endpoint_url="https://s3.amazonaws.com"),
        ConnectTimeoutError(endpoint_url="https://s3.amazonaws.com"),
        ReadTimeoutError(
            endpoint_url="https://s3.amazonaws.com", proxy_url="http://proxy"
        ),
        ConnectionClosedError(endpoint_url="https://s3.amazonaws.com"),
        BotoCoreError(),
        TimeoutError("Local timeout"),
        ConnectionResetError("Connection reset"),
    ],
)
async def test_transient_network_failures_raise_retryable_job_error(
    network_error: Exception,
) -> None:
    mock_boto = MagicMock()
    mock_boto.put_object.side_effect = network_error
    client = S3Client(_make_settings(), boto_client=mock_boto)

    with pytest.raises(RetryableJobError):
        await client.put_bytes("imports/job/preview.pdf", b"bytes", "application/pdf")


@pytest.mark.asyncio
async def test_error_context_escapes_key_and_does_not_expose_it_in_exception(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mock_boto = MagicMock()
    mock_boto.put_object.side_effect = EndpointConnectionError(
        endpoint_url="https://s3.amazonaws.com"
    )
    client = S3Client(_make_settings(), boto_client=mock_boto)
    unsafe_key = "sources/exam.pdf\nforged-log-line"

    with (
        caplog.at_level(logging.WARNING, logger="app.clients.s3_client"),
        pytest.raises(RetryableJobError) as raised,
    ):
        await client.put_bytes(unsafe_key, b"bytes", "application/pdf")

    assert unsafe_key not in str(raised.value)
    assert "\\nforged-log-line" in caplog.text
    assert "\nforged-log-line" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "status_code"),
    [
        ("SlowDown", 503),
        ("Throttling", 429),
        ("ServiceUnavailable", 503),
        ("RequestTimeout", 400),
        ("RequestTimeoutException", 400),
        ("RequestThrottledException", 400),
        ("ThrottledException", 400),
        ("TooManyRequestsException", 400),
        ("UnknownCode", 429),
        ("InternalError", 500),
        ("UnknownCode", 502),
        ("UnknownCode", 504),
    ],
)
async def test_retryable_client_errors_raise_retryable_job_error(
    code: str,
    status_code: int,
) -> None:
    mock_boto = MagicMock()
    mock_boto.put_object.side_effect = _make_client_error(code, status_code)
    client = S3Client(_make_settings(), boto_client=mock_boto)

    with pytest.raises(RetryableJobError):
        await client.put_bytes("imports/job/preview.pdf", b"bytes", "application/pdf")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "status_code"),
    [
        ("AccessDenied", 403),
        ("NoSuchBucket", 404),
        ("InvalidAccessKeyId", 403),
        ("SignatureDoesNotMatch", 403),
        ("InvalidBucketName", 400),
        ("AccessDenied", 503),
        ("UnknownCode", 401),
        ("UnknownCode", 409),
        ("UnknownCode", 501),
    ],
)
async def test_permanent_client_errors_raise_permanent_job_error(
    code: str,
    status_code: int,
) -> None:
    mock_boto = MagicMock()
    mock_boto.put_object.side_effect = _make_client_error(code, status_code)
    client = S3Client(_make_settings(), boto_client=mock_boto)

    with pytest.raises(PermanentJobError):
        await client.put_bytes("imports/job/preview.pdf", b"bytes", "application/pdf")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "cred_error",
    [
        NoCredentialsError(),
        PartialCredentialsError(provider="env", cred_var="AWS_SECRET_ACCESS_KEY"),
    ],
)
async def test_credential_errors_raise_permanent_job_error(
    cred_error: Exception,
) -> None:
    mock_boto = MagicMock()
    mock_boto.put_object.side_effect = cred_error
    client = S3Client(_make_settings(), boto_client=mock_boto)

    with pytest.raises(PermanentJobError, match="missing or incomplete"):
        await client.put_bytes("imports/job/preview.pdf", b"bytes", "application/pdf")


@pytest.mark.asyncio
async def test_sdk_client_uses_settings_and_is_created_only_once() -> None:
    sdk_client = MagicMock()
    sdk_client.get_object.return_value = {"Body": BytesIO(b"stored")}
    settings = _make_settings(
        bucket="custom-bucket",
        region="eu-west-1",
        access_key=None,
        secret_key=None,
        endpoint_url="http://localhost:4566",
        connect_timeout=2.5,
        read_timeout=12.0,
        max_attempts=2,
    )

    with patch(
        "app.clients.s3_client.boto3.client", return_value=sdk_client
    ) as factory:
        client = S3Client(settings)
        await client.put_bytes("imports/job/a.bin", b"a", "application/octet-stream")
        assert await client.get_object("imports/job/a.bin") == b"stored"

    factory.assert_called_once()
    service_name = factory.call_args.args[0]
    kwargs = factory.call_args.kwargs
    assert service_name == "s3"
    assert kwargs["region_name"] == "eu-west-1"
    assert kwargs["endpoint_url"] == "http://localhost:4566"
    assert "aws_access_key_id" not in kwargs
    assert "aws_secret_access_key" not in kwargs

    sdk_config = kwargs["config"]
    assert sdk_config.connect_timeout == 2.5
    assert sdk_config.read_timeout == 12.0
    assert sdk_config.retries == {"mode": "standard", "total_max_attempts": 2}


@pytest.mark.parametrize(
    ("access_key", "secret_key"),
    [("only-access", None), (None, "only-secret")],
)
def test_partial_explicit_settings_credentials_fail_fast(
    access_key: str | None,
    secret_key: str | None,
) -> None:
    with pytest.raises(PermanentJobError, match="credential set"):
        S3Client(_make_settings(access_key=access_key, secret_key=secret_key))


def test_session_token_without_key_pair_fails_fast() -> None:
    with pytest.raises(PermanentJobError, match="credential set"):
        S3Client(
            _make_settings(
                access_key=None,
                secret_key=None,
                session_token="orphan-session-token",
            )
        )


@pytest.mark.asyncio
async def test_explicit_temporary_credentials_include_session_token() -> None:
    sdk_client = MagicMock()
    settings = _make_settings(
        access_key="temporary-access",
        secret_key="temporary-secret",
        session_token="temporary-session-token",
    )

    with patch(
        "app.clients.s3_client.boto3.client", return_value=sdk_client
    ) as factory:
        client = S3Client(settings)
        await client.put_bytes("imports/job/result.json", b"{}", "application/json")

    kwargs = factory.call_args.kwargs
    assert kwargs["aws_access_key_id"] == "temporary-access"
    assert kwargs["aws_secret_access_key"] == "temporary-secret"
    assert kwargs["aws_session_token"] == "temporary-session-token"


@pytest.mark.parametrize(
    "endpoint_url",
    [
        "localhost:4566",
        "ftp://localhost/s3",
        "http://[broken",
        "http://localhost:not-a-port",
        "http://local host:9000",
        "http://%zz:9000",
        "https://.",
    ],
)
def test_invalid_endpoint_url_fails_fast(endpoint_url: str) -> None:
    with pytest.raises(PermanentJobError, match="endpoint URL"):
        S3Client(_make_settings(endpoint_url=endpoint_url))


def test_s3_settings_load_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    monkeypatch.setenv("AWS_S3_BUCKET", "environment-bucket")
    monkeypatch.setenv("AWS_S3_ENDPOINT_URL", "http://localhost:9000")
    monkeypatch.setenv("AWS_S3_CONNECT_TIMEOUT_SECONDS", "1.5")
    monkeypatch.setenv("AWS_S3_READ_TIMEOUT_SECONDS", "9")
    monkeypatch.setenv("AWS_S3_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("EXAM_IMPORT_ARTIFACT_PREFIX", "exam-import-local")

    settings = Settings(_env_file=None)

    assert settings.aws_region == "us-west-2"
    assert settings.aws_s3_bucket == "environment-bucket"
    assert settings.aws_s3_endpoint_url == "http://localhost:9000"
    assert settings.aws_s3_connect_timeout_seconds == 1.5
    assert settings.aws_s3_read_timeout_seconds == 9
    assert settings.aws_s3_max_attempts == 2
    assert settings.exam_import_artifact_prefix == "exam-import-local"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "configuration_error",
    [
        NoRegionError(),
        ParamValidationError(report="invalid S3 parameter"),
        InvalidS3UsEast1RegionalEndpointConfigError(
            s3_us_east_1_regional_endpoint_config="invalid"
        ),
        UnknownCredentialError(name="invalid-source"),
        UnsupportedS3ConfigurationError(msg="unsupported addressing mode"),
    ],
)
async def test_sdk_configuration_errors_are_permanent(
    configuration_error: Exception,
) -> None:
    sdk_client = MagicMock()
    sdk_client.put_object.side_effect = configuration_error
    client = S3Client(_make_settings(), boto_client=sdk_client)

    with pytest.raises(PermanentJobError, match="deployment configuration"):
        await client.put_bytes("imports/job/result.json", b"{}", "application/json")
