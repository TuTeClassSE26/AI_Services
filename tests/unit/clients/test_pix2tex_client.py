"""Unit tests for Pix2TexClient without a real model."""

from __future__ import annotations

import time

import pytest

from app.clients.pix2tex_client import Pix2TexClient
from app.core.config import get_settings
from app.core.exceptions import PermanentJobError, RetryableJobError


@pytest.mark.asyncio
async def test_empty_image_is_permanent() -> None:
    client = Pix2TexClient(recognizer=lambda _image: r"x")
    with pytest.raises(PermanentJobError, match="empty"):
        await client.recognize(b"")


@pytest.mark.asyncio
async def test_oversized_image_is_permanent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "exam_import_pix2tex_max_image_bytes", 4)
    client = Pix2TexClient(recognizer=lambda _image: r"x")
    with pytest.raises(PermanentJobError, match="size limit"):
        await client.recognize(b"12345")


@pytest.mark.asyncio
async def test_unconfigured_recognizer_is_permanent() -> None:
    client = Pix2TexClient(recognizer=None)
    with pytest.raises(PermanentJobError, match="not configured"):
        await client.recognize(b"png")


@pytest.mark.asyncio
async def test_timeout_is_retryable() -> None:
    def _slow(_image: bytes) -> str:
        time.sleep(0.2)
        return r"x"

    client = Pix2TexClient(recognizer=_slow, timeout_seconds=0.01)
    with pytest.raises(RetryableJobError, match="timed out"):
        await client.recognize(b"png")


@pytest.mark.asyncio
async def test_strips_latex_and_maps_none_to_empty() -> None:
    client = Pix2TexClient(recognizer=lambda _image: "  \\frac{a}{b}  ")
    assert await client.recognize(b"png") == r"\frac{a}{b}"

    empty_client = Pix2TexClient(recognizer=lambda _image: None)  # type: ignore[arg-type,return-value]
    assert await empty_client.recognize(b"png") == ""
