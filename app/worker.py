"""Entry point for the asynchronous AI worker runtime."""

import asyncio
import logging
import signal
import sys

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.workers.composition import (
    build_configured_exam_import_pipeline,
    build_content_processing_pipeline,
    build_worker_runtime,
)

logger = logging.getLogger(__name__)


async def main() -> None:
    """Start the AI worker runtime with composed pipeline adapters and handle shutdown."""
    settings = get_settings()
    configure_logging(settings.app_env)

    logger.info("Initializing exam import pipeline and worker runtime...")
    pipeline = build_configured_exam_import_pipeline(settings)
    content_pipeline = build_content_processing_pipeline(settings)
    runtime = build_worker_runtime(settings, pipeline, content_pipeline)

    stop_event = asyncio.Event()

    def _signal_handler() -> None:
        logger.info("Shutdown signal received; initiating graceful worker shutdown...")
        stop_event.set()

    loop = asyncio.get_running_loop()
    if sys.platform != "win32":
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, _signal_handler)

    try:
        logger.info("Starting RabbitMQ worker runtime...")
        await runtime.start()
        logger.info("Worker runtime is running and listening for AI jobs.")

        if sys.platform == "win32":
            # On Windows, poll until KeyboardInterrupt or stop_event is set
            while not stop_event.is_set():
                await asyncio.sleep(1.0)
        else:
            await stop_event.wait()

    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Worker execution interrupted.")
    except Exception as exc:
        logger.exception("Fatal error occurred in worker runtime: %s", exc)
        raise
    finally:
        logger.info("Closing worker runtime connections...")
        await runtime.close()
        logger.info("Worker runtime closed cleanly.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
