"""Entry point for the asynchronous AI worker runtime."""

import asyncio
import logging

from app.core.config import get_settings
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


async def main() -> None:
    """Initialize worker dependencies before starting RabbitMQ consumption."""
    settings = get_settings()
    configure_logging(settings.app_env)

    # Future milestones will connect RabbitMQ, register job handlers, and consume.
    logger.info("AI worker scaffold initialized; consumer is not implemented yet")


if __name__ == "__main__":
    asyncio.run(main())
