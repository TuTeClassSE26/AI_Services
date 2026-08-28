"""Thin Pix2Tex client that never leaks model SDK types."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass

from app.core.config import get_settings
from app.core.exceptions import PermanentJobError, RetryableJobError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class FormulaOcrResult:
    """LaTeX string plus optional mean token confidence from Pix2Tex."""

    latex: str
    confidence: float | None = None


Recognizer = Callable[[bytes], str | FormulaOcrResult | tuple[str, float | None]]


def normalize_recognizer_output(
    raw: str | FormulaOcrResult | tuple[str, float | None] | None,
) -> FormulaOcrResult:
    """Normalize legacy str / tuple recognizers into ``FormulaOcrResult``."""
    if raw is None:
        return FormulaOcrResult(latex="", confidence=None)
    if isinstance(raw, FormulaOcrResult):
        return FormulaOcrResult(
            latex=(raw.latex or "").strip(),
            confidence=raw.confidence,
        )
    if isinstance(raw, tuple) and len(raw) == 2:
        latex, confidence = raw
        return FormulaOcrResult(
            latex=str(latex or "").strip(),
            confidence=float(confidence) if confidence is not None else None,
        )
    return FormulaOcrResult(latex=str(raw).strip(), confidence=None)


class Pix2TexClient:
    """Run formula OCR through an injected recognizer.

    The real Pix2Tex model is not imported here. Tests and the composition
    root inject a callable. Timeout wraps the entire recognize call.

    Args:
        recognizer: Sync ``image_bytes -> latex`` callable (or result with
            confidence). Missing means Pix2Tex is not configured.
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

    async def recognize(self, image_bytes: bytes) -> FormulaOcrResult:
        """Convert a formula image to LaTeX (+ optional confidence).

        Args:
            image_bytes: Encoded page or crop image.

        Returns:
            ``FormulaOcrResult`` with stripped LaTeX (may be empty).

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
            raw = await asyncio.wait_for(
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

        result = normalize_recognizer_output(raw)
        logger.info(
            "Pix2Tex recognition succeeded image_bytes=%s latex_chars=%s "
            "confidence=%s",
            len(image_bytes),
            len(result.latex),
            result.confidence,
        )
        return result
