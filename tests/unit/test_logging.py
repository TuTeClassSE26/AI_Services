"""Unit tests for worker logging configuration."""

import logging

from app.core.logging import configure_logging


def test_configure_logging_keeps_sdk_loggers_quiet(monkeypatch) -> None:
    monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: None)
    configure_logging("development")
    assert logging.getLogger("botocore").level == logging.WARNING
    assert logging.getLogger("boto3").level == logging.WARNING
    assert logging.getLogger("s3transfer").level == logging.WARNING
    assert logging.getLogger("aio_pika").level == logging.WARNING
    assert logging.getLogger("aiormq").level == logging.WARNING
