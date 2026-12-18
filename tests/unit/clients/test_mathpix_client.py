"""Unit tests for MathpixClient with mocked HTTP."""

from __future__ import annotations

import json
from io import BytesIO
from zipfile import ZipFile

import httpx
import pytest
from app.clients.mathpix_client import MathpixClient, parse_lines_json
from app.core.config import Settings
from app.core.exceptions import PermanentJobError, RetryableJobError


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        mathpix_app_id="app-id",
        mathpix_app_key="app-key",
        mathpix_timeout_seconds=5,
        mathpix_poll_interval_seconds=0.01,
    )


class _FakeResponse:
    def __init__(self, status_code: int, content: bytes) -> None:
        self.status_code = status_code
        self.content = content


class _FakeHttp:
    def __init__(self, responses: dict[tuple[str, str], _FakeResponse]) -> None:
        self._responses = responses
        self.calls: list[tuple[str, str]] = []

    async def request(self, method: str, url: str, **kwargs) -> _FakeResponse:
        del kwargs
        self.calls.append((method, url))
        key = (method.upper(), url)
        if key not in self._responses:
            raise AssertionError(f"unexpected request {key}")
        return self._responses[key]


def _lines_payload() -> bytes:
    return json.dumps(
        {
            "pages": [
                {
                    "page": 1,
                    "page_width": 100,
                    "page_height": 200,
                    "lines": [
                        {
                            "id": "l1",
                            "type": "paragraph",
                            "text": "Câu 1",
                            "text_display": "Câu 1",
                            "region": {
                                "top_left_x": 10,
                                "top_left_y": 20,
                                "width": 40,
                                "height": 10,
                            },
                            "confidence_rate": 0.9,
                        }
                    ],
                }
            ]
        }
    ).encode("utf-8")


def _zip_bytes() -> bytes:
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("result.mmd", "# exam")
        archive.writestr("fig_001.png", b"\x89PNG\r\n\x1a\nfigure")
    return buffer.getvalue()


@pytest.mark.asyncio
async def test_process_document_submit_poll_download() -> None:
    zip_bytes = _zip_bytes()
    http_client = _FakeHttp(
        {
            ("POST", "https://api.mathpix.com/v3/pdf"): _FakeResponse(
                200, json.dumps({"pdf_id": "pdf-1"}).encode()
            ),
            ("GET", "https://api.mathpix.com/v3/pdf/pdf-1"): _FakeResponse(
                200, json.dumps({"status": "completed"}).encode()
            ),
            ("GET", "https://api.mathpix.com/v3/pdf/pdf-1.mmd"): _FakeResponse(
                200, b"# mmd"
            ),
            ("GET", "https://api.mathpix.com/v3/pdf/pdf-1.lines.json"): _FakeResponse(
                200, _lines_payload()
            ),
            ("GET", "https://api.mathpix.com/v3/pdf/pdf-1.mmd.zip"): _FakeResponse(
                200, zip_bytes
            ),
        }
    )
    client = MathpixClient(_settings(), http_client=http_client)

    result = await client.process_document(b"%PDF-1.4", "exam.pdf")

    assert result.pdf_id == "pdf-1"
    assert result.mmd == "# mmd"
    assert len(result.pages) == 1
    assert result.pages[0].lines[0].text == "Câu 1"
    assert result.figures[0].filename == "fig_001.png"


@pytest.mark.asyncio
async def test_missing_credentials_are_permanent() -> None:
    client = MathpixClient(Settings(_env_file=None), http_client=_FakeHttp({}))
    with pytest.raises(PermanentJobError, match="not configured"):
        await client.process_document(b"pdf", "exam.pdf")


@pytest.mark.asyncio
async def test_empty_input_is_permanent() -> None:
    client = MathpixClient(_settings(), http_client=_FakeHttp({}))
    with pytest.raises(PermanentJobError, match="empty"):
        await client.process_document(b"", "exam.pdf")


@pytest.mark.asyncio
async def test_http_401_is_permanent() -> None:
    http_client = _FakeHttp(
        {
            ("POST", "https://api.mathpix.com/v3/pdf"): _FakeResponse(401, b"nope"),
        }
    )
    client = MathpixClient(_settings(), http_client=http_client)
    with pytest.raises(PermanentJobError, match="rejected"):
        await client.submit_pdf(b"pdf", "exam.pdf")


@pytest.mark.asyncio
async def test_http_429_is_retryable() -> None:
    http_client = _FakeHttp(
        {
            ("POST", "https://api.mathpix.com/v3/pdf"): _FakeResponse(429, b"slow"),
        }
    )
    client = MathpixClient(_settings(), http_client=http_client)
    with pytest.raises(RetryableJobError, match="transient"):
        await client.submit_pdf(b"pdf", "exam.pdf")


@pytest.mark.asyncio
async def test_timeout_is_retryable() -> None:
    class _TimeoutHttp:
        async def request(self, *args, **kwargs):
            del args, kwargs
            raise httpx.TimeoutException("slow")

    client = MathpixClient(_settings(), http_client=_TimeoutHttp())
    with pytest.raises(RetryableJobError, match="timed out"):
        await client.submit_pdf(b"pdf", "exam.pdf")


@pytest.mark.asyncio
async def test_processing_password_error_is_permanent() -> None:
    http_client = _FakeHttp(
        {
            ("GET", "https://api.mathpix.com/v3/pdf/pdf-1"): _FakeResponse(
                200,
                json.dumps({"status": "error", "error": "password protected"}).encode(),
            ),
        }
    )
    client = MathpixClient(_settings(), http_client=http_client)
    with pytest.raises(PermanentJobError, match="rejected"):
        await client.wait_until_completed("pdf-1")


def test_parse_lines_json_maps_region_polygon() -> None:
    pages = parse_lines_json(_lines_payload())
    assert pages[0].width == 100
    assert pages[0].lines[0].polygon[:2] == (10.0, 20.0)


def test_parse_lines_json_maps_parent_id_and_column() -> None:
    payload = json.dumps(
        {
            "pages": [
                {
                    "page": 1,
                    "page_width": 100,
                    "page_height": 200,
                    "lines": [
                        {
                            "id": "child",
                            "type": "list_item",
                            "parent_id": "wrap",
                            "column": 1,
                            "text": "(a) PVC",
                            "text_display": "(a) PVC",
                        }
                    ],
                }
            ]
        }
    ).encode("utf-8")
    pages = parse_lines_json(payload)
    line = pages[0].lines[0]
    assert line.parent_id == "wrap"
    assert line.column == 1
    assert line.line_type == "list_item"


@pytest.mark.asyncio
async def test_process_document_content_does_not_download_lines_json() -> None:
    zip_bytes = _zip_bytes()
    http_client = _FakeHttp(
        {
            ("POST", "https://api.mathpix.com/v3/pdf"): _FakeResponse(
                200, json.dumps({"pdf_id": "pdf-2"}).encode()
            ),
            ("GET", "https://api.mathpix.com/v3/pdf/pdf-2"): _FakeResponse(
                200, json.dumps({"status": "completed"}).encode()
            ),
            ("GET", "https://api.mathpix.com/v3/pdf/pdf-2.mmd"): _FakeResponse(
                200, b"# body"
            ),
            ("GET", "https://api.mathpix.com/v3/pdf/pdf-2.mmd.zip"): _FakeResponse(
                200, zip_bytes
            ),
        }
    )
    client = MathpixClient(_settings(), http_client=http_client)

    result = await client.process_document_content(b"%PDF-1.4", "answer.pdf")

    assert result.pdf_id == "pdf-2"
    assert result.mmd == "# body"
    assert result.figures[0].filename == "fig_001.png"
    assert all("lines.json" not in url for _, url in http_client.calls)


@pytest.mark.asyncio
async def test_process_image_maps_line_data_and_latex() -> None:
    body = {
        "text": "AB = AC",
        "latex_styled": "AB = AC",
        "confidence": 0.88,
        "line_data": [
            {
                "type": "text",
                "text": "AB = AC",
                "confidence": 0.9,
                "cnt": [[1, 2], [10, 2], [10, 8], [1, 8]],
            },
            {
                "type": "diagram",
                "cnt": [[20, 20], [80, 20], [80, 70], [20, 70]],
            },
        ],
    }
    http_client = _FakeHttp(
        {
            ("POST", "https://api.mathpix.com/v3/text"): _FakeResponse(
                200, json.dumps(body).encode()
            )
        }
    )
    client = MathpixClient(_settings(), http_client=http_client)

    result = await client.process_image(b"\x89PNG\r\n\x1a\nimage", "image/png")

    assert result.text == "AB = AC"
    assert result.latex == "AB = AC"
    assert result.confidence == 0.88
    assert result.line_data[0].line_type == "text"
    assert result.line_data[1].line_type == "diagram"
    assert result.line_data[1].polygon[0] == (20.0, 20.0)


@pytest.mark.asyncio
async def test_process_image_bills_vendor_cost_to_active_meter() -> None:
    from app.core.usage_meter import metering

    http_client = _FakeHttp(
        {
            ("POST", "https://api.mathpix.com/v3/text"): _FakeResponse(
                200, json.dumps({"text": "x = 1"}).encode()
            )
        }
    )
    client = MathpixClient(_settings(), http_client=http_client)

    with metering() as meter:
        await client.process_image(b"\x89PNG\r\n\x1a\nimage", "image/png")

    assert meter.cost_usd == pytest.approx(0.002)
    assert meter.input_tokens == 0
    assert not meter.is_empty


@pytest.mark.asyncio
async def test_process_document_bills_per_page_from_status_pages() -> None:
    from app.core.usage_meter import metering

    http_client = _FakeHttp(
        {
            ("POST", "https://api.mathpix.com/v3/pdf"): _FakeResponse(
                200, json.dumps({"pdf_id": "pdf-1"}).encode()
            ),
            ("GET", "https://api.mathpix.com/v3/pdf/pdf-1"): _FakeResponse(
                200, json.dumps({"status": "completed", "num_pages": 4}).encode()
            ),
            ("GET", "https://api.mathpix.com/v3/pdf/pdf-1.mmd"): _FakeResponse(
                200, b"# mmd"
            ),
            ("GET", "https://api.mathpix.com/v3/pdf/pdf-1.lines.json"): _FakeResponse(
                200, _lines_payload()
            ),
            ("GET", "https://api.mathpix.com/v3/pdf/pdf-1.mmd.zip"): _FakeResponse(
                200, _zip_bytes()
            ),
        }
    )
    client = MathpixClient(_settings(), http_client=http_client)

    with metering() as meter:
        await client.process_document(b"%PDF-1.4", "exam.pdf")

    assert meter.cost_usd == pytest.approx(0.005 * 4)


@pytest.mark.asyncio
async def test_failed_image_request_is_not_billed() -> None:
    from app.core.usage_meter import metering

    http_client = _FakeHttp(
        {
            ("POST", "https://api.mathpix.com/v3/text"): _FakeResponse(401, b"{}"),
        }
    )
    client = MathpixClient(_settings(), http_client=http_client)

    with metering() as meter:
        with pytest.raises(PermanentJobError):
            await client.process_image(b"\x89PNG\r\n\x1a\nimage", "image/png")

    assert meter.cost_usd == 0
