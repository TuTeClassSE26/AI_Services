"""Thin Pix2Tex client that never leaks model SDK types."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from app.core.config import get_settings
from app.core.exceptions import PermanentJobError, RetryableJobError

logger = logging.getLogger(__name__)

Recognizer = Callable[[bytes], str]


class Pix2TexClient:
    """Run formula OCR through an injected recognizer.

    The real Pix2Tex model is not imported here. Tests and the composition
    root inject a callable. Timeout wraps the entire recognize call.

    Args:
        recognizer: Sync ``image_bytes -> latex`` callable. Missing means
            Pix2Tex is not configured.
        timeout_seconds: Maximum seconds for one recognition call.
    """

    def __init__(
        self,
        recognizer: Recognizer | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self._recognizer = recognizer
        settings = get_settings()
        if timeout_seconds is None:
            timeout_seconds = settings.exam_import_pix2tex_timeout_seconds
        self._timeout_seconds = timeout_seconds
        self._max_image_bytes = settings.exam_import_pix2tex_max_image_bytes

    async def recognize(self, image_bytes: bytes) -> str:
        """Convert a formula image to LaTeX.

        Args:
            image_bytes: Encoded page or crop image.

        Returns:
            Stripped LaTeX, or an empty string when the model produced nothing.

        Raises:
            PermanentJobError: Image is empty, too large, or no recognizer
                is configured.
            RetryableJobError: Timeout or transient recognition failure.
        """
        if not image_bytes:
            logger.error("Pix2Tex rejected reason=%s", "empty_image")
            raise PermanentJobError("Pix2Tex image is empty.")
        if len(image_bytes) > self._max_image_bytes:
            logger.error(
                "Pix2Tex rejected reason=%s size_bytes=%s limit_bytes=%s",
                "image_too_large",
                len(image_bytes),
                self._max_image_bytes,
            )
            raise PermanentJobError("Pix2Tex image exceeds the size limit.")
        if self._recognizer is None:
            logger.error("Pix2Tex rejected reason=%s", "not_configured")
            raise PermanentJobError("Pix2Tex recognizer is not configured.")

        try:
            latex = await asyncio.wait_for(
                asyncio.to_thread(self._recognizer, image_bytes),
                timeout=self._timeout_seconds,
            )
        except TimeoutError as error:
            logger.warning(
                "Pix2Tex recognition timed out timeout_seconds=%s",
                self._timeout_seconds,
            )
            raise RetryableJobError("Pix2Tex recognition timed out.") from error
        except (PermanentJobError, RetryableJobError):
            raise
        except Exception as error:
            logger.warning(
                "Pix2Tex recognition failed error_type=%s",
                type(error).__name__,
            )
            raise RetryableJobError(
                "Pix2Tex recognition failed transiently."
            ) from error

        if latex is None:
            return ""
        stripped = str(latex).strip()
        logger.info(
            "Pix2Tex recognition succeeded image_bytes=%s latex_chars=%s",
            len(image_bytes),
            len(stripped),
        )
        return stripped
