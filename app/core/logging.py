"""Application logging configuration."""

import logging

_NOISY_LOGGERS = (
    "botocore",
    "boto3",
    "s3transfer",
    "urllib3",
    "aiobotocore",
    "aio_pika",
    "aiormq",
    "pamqp",
)


def configure_logging(app_env: str) -> None:
    """Configure a concise process-wide log format.

    AWS and AMQP SDK loggers stay at WARNING even in development so protocol
    frames and request signing never flood worker logs.
    """
    level = logging.DEBUG if app_env.lower() == "development" else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    for name in _NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
