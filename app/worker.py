"""Entry point for the asynchronous AI worker runtime."""

import asyncio
import logging

from app.core.config import get_settings
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


async def main() -> None:
    """Document the remaining composition step for provider implementations."""
    settings = get_settings()
    configure_logging(settings.app_env)

    # Messaging and handler registration are implemented in WorkerRuntime. Keep
    # this entrypoint fail-safe until real provider adapters are composed; an
    # empty consumer would dead-letter valid production commands.
    logger.info(
        "AI worker infrastructure is ready; compose exam-import stage adapters "
        "before enabling consumption (see docs/EXAM_IMPORT_PIPELINE.md)"
    )


if __name__ == "__main__":
    asyncio.run(main())
