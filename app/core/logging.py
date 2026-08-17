"""Application logging configuration."""

import logging


def configure_logging(app_env: str) -> None:
    """Configure a concise process-wide log format."""
    level = logging.DEBUG if app_env.lower() == "development" else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
