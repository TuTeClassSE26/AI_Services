"""Unit tests for Azure layout mapping without calling Azure."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from azure.core.exceptions import HttpResponseError, ServiceRequestError

from app.clients.azure_document_client import (
    AzureDocumentClient,
    AzureLayoutPage,
    AzureLayoutRegion,
    AzureLayoutResult,
    flatten_polygon,
    layout_result_from_analyze_result,
)
from app.core.config import Settings
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import BlockType, CandidateSource, SourceDocumentType
from app.services.exam_import.azure_layout_extractor import (
    AzureLayoutExtractor,
    normalize_polygon,
)
from app.services.exam_import_stages import PreviewDocument, SourceDocument

_FIXTURE_DIR = Path(__file__).resolve().parents[3] / "fixtures" / "exam_import"


def _layout_from_json(path: Path) -> AzureLayoutResult:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return AzureLayoutResult(
        pages=tuple(
            AzureLayoutPage(
                page_number=page["page_number"],
                width=page["width"],
                height=page["height"],
            )
            for page in payload["pages"]
        ),
        regions=tuple(
            AzureLayoutRegion(
                kind=region["kind"],
                page_number=region["page_number"],
                text=region["text"],
                polygon=tuple(region["polygon"]),
                confidence=region["confidence"],
            )
            for region in payload["regions"]
        ),
    )


def _source(name: str = "exam.pdf") -> SourceDocument:
    return SourceDocument(b"%PDF-1.4 fake", SourceDocumentType.PDF, name)


def _preview(page_count: int = 1) -> PreviewDocument:
    return PreviewDocument(pdf_content=b"%PDF-1.4 preview", page_count=page_count)


def _portrait_result() -> AzureLayoutResult:
    return AzureLayoutResult(
        pages=(AzureLayoutPage(page_number=1, width=8.5, height=11.0),),
        regions=(
            AzureLayoutRegion(
                kind="text",
                page_number=1,
                text="Cau 1. Tinh 2 + 2",
                polygon=(1.0, 1.0, 7.0, 1.0, 7.0, 2.0, 1.0, 2.0),
                confidence=0.92,
            ),
            AzureLayoutRegion(
                kind="formula",
                page_number=1,
                text="2+2=4",
                polygon=(1.0, 2.5, 3.0, 2.5, 3.0, 3.0, 1.0, 3.0),
                confidence=0.21,
            ),
            AzureLayoutRegion(
                kind="table",
                page_number=1,
                text="A B C D",
                polygon=(1.0, 4.0, 7.5, 4.0, 7.5, 6.0, 1.0, 6.0),
                confidence=None,
            ),
            AzureLayoutRegion(
                kind="image",
                page_number=1,
                text=None,
                polygon=(1.0, 7.0, 4.0, 7.0, 4.0, 9.0, 1.0, 9.0),
                confidence=0.4,
            ),
        ),
    )


def _landscape_result() -> AzureLayoutResult:
    return AzureLayoutResult(
        pages=(AzureLayoutPage(page_number=1, width=11.0, height=8.5),),
        regions=(
            AzureLayoutRegion(
                kind="text",
                page_number=1,
                text="Landscape stem",
                polygon=(1.0, 1.0, 10.0, 1.0, 10.0, 2.0, 1.0, 2.0),
                confidence=0.8,
            ),
        ),
    )


@pytest.mark.asyncio
async def test_valid_layout_maps_to_raw_extraction() -> None:
    client = AsyncMock()
    client.analyze_layout.return_value = _layout_from_json(
        _FIXTURE_DIR / "azure_layout.json"
    )
    extractor = AzureLayoutExtractor(client)

    preview = _preview(page_count=2)
    result = await extractor.extract(_source(), preview)

    expected = json.loads(
        (_FIXTURE_DIR / "expected" / "raw_extraction.json").read_text(encoding="utf-8")
    )
    kinds = {block.kind for block in result.blocks}
    assert kinds == {
        BlockType.TEXT,
        BlockType.FORMULA,
        BlockType.TABLE,
        BlockType.IMAGE,
    }
    assert [block.source_id for block in result.blocks] == [
        item["sourceId"] for item in expected["blocks"]
    ]
    assert {block.page_number for block in result.blocks} == {1, 2}
    assert all(block.bbox is not None for block in result.blocks)
    assert all(block.source_id.startswith("azure-") for block in result.blocks)
    assert all(block.candidate is not None for block in result.blocks)
    low_confidence = [
        block.candidate.confidence
        for block in result.blocks
        if block.candidate is not None
        and block.candidate.confidence is not None
        and block.candidate.confidence < 0.3
    ]
    assert low_confidence
    assert all(type(block).__module__.startswith("app.") for block in result.blocks)
    client.analyze_layout.assert_awaited_once_with(preview.pdf_content)


@pytest.mark.asyncio
async def test_low_confidence_ocr_keeps_azure_candidate() -> None:
    client = AsyncMock()
    client.analyze_layout.return_value = _portrait_result()
    extractor = AzureLayoutExtractor(client)

    result = await extractor.extract(_source(), _preview())

    formula = next(block for block in result.blocks if block.kind == BlockType.FORMULA)
    assert formula.candidate is not None
    assert formula.candidate.source == CandidateSource.AZURE
    assert formula.candidate.confidence == 0.21
    assert formula.candidate.value == "2+2=4"


@pytest.mark.asyncio
async def test_missing_region_fields_are_skipped_not_swallowed_silently(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = AsyncMock()
    client.analyze_layout.return_value = AzureLayoutResult(
        pages=(AzureLayoutPage(page_number=1, width=8.5, height=11.0),),
        regions=(
            AzureLayoutRegion(
                kind="text",
                page_number=1,
                text="Keep me",
                polygon=(1.0, 1.0, 2.0, 1.0, 2.0, 2.0, 1.0, 2.0),
                confidence=0.9,
            ),
            AzureLayoutRegion(
                kind="text",
                page_number=1,
                text="No polygon",
                polygon=(),
                confidence=0.9,
            ),
            SimpleNamespace(kind=None, page_number=1, text="bad", polygon=(1, 1, 2, 2)),  # type: ignore[arg-type]
        ),
    )
    extractor = AzureLayoutExtractor(client)

    with caplog.at_level("WARNING"):
        result = await extractor.extract(_source(), _preview())

    assert len(result.blocks) == 1
    assert result.blocks[0].text == "Keep me"
    assert "Skipping Azure region" in caplog.text


@pytest.mark.asyncio
async def test_empty_layout_is_permanent() -> None:
    client = AsyncMock()
    client.analyze_layout.return_value = AzureLayoutResult(pages=(), regions=())
    extractor = AzureLayoutExtractor(client)

    with pytest.raises(PermanentJobError):
        await extractor.extract(_source(), _preview())


@pytest.mark.asyncio
async def test_empty_preview_is_permanent() -> None:
    client = AsyncMock()
    extractor = AzureLayoutExtractor(client)

    with pytest.raises(PermanentJobError):
        await extractor.extract(
            _source(), PreviewDocument(pdf_content=b"", page_count=0)
        )
    client.analyze_layout.assert_not_awaited()


@pytest.mark.asyncio
async def test_provider_timeout_is_retryable() -> None:
    client = AsyncMock()
    client.analyze_layout.side_effect = RetryableJobError(
        "Azure layout analysis timed out."
    )
    extractor = AzureLayoutExtractor(client)

    with pytest.raises(RetryableJobError):
        await extractor.extract(_source(), _preview())


@pytest.mark.asyncio
async def test_provider_auth_error_is_permanent() -> None:
    client = AsyncMock()
    client.analyze_layout.side_effect = PermanentJobError(
        "Azure layout rejected the document or credentials."
    )
    extractor = AzureLayoutExtractor(client)

    with pytest.raises(PermanentJobError):
        await extractor.extract(_source(), _preview())


@pytest.mark.asyncio
async def test_portrait_and_landscape_bboxes_stay_normalized() -> None:
    client = AsyncMock()
    extractor = AzureLayoutExtractor(client)

    client.analyze_layout.return_value = _portrait_result()
    portrait = await extractor.extract(_source(), _preview())
    client.analyze_layout.return_value = _landscape_result()
    landscape = await extractor.extract(_source(), _preview())

    for result in (portrait, landscape):
        for block in result.blocks:
            assert block.bbox is not None
            assert 0 <= block.bbox.x <= 1
            assert 0 <= block.bbox.y <= 1
            assert 0 < block.bbox.width <= 1
            assert 0 < block.bbox.height <= 1
            assert block.bbox.x + block.bbox.width <= 1
            assert block.bbox.y + block.bbox.height <= 1


def test_normalize_polygon_handles_full_page_edges() -> None:
    bbox = normalize_polygon((0.0, 0.0, 8.5, 0.0, 8.5, 11.0, 0.0, 11.0), 8.5, 11.0)
    assert bbox is not None
    assert bbox.x == 0.0
    assert bbox.y == 0.0
    assert bbox.width == 1.0
    assert bbox.height == 1.0


@pytest.mark.asyncio
async def test_client_maps_timeout_to_retryable() -> None:
    poller = AsyncMock()
    poller.result.side_effect = TimeoutError()
    sdk = AsyncMock()
    sdk.begin_analyze_document.return_value = poller
    client = AzureDocumentClient(Settings(), sdk_client=sdk)

    with pytest.raises(RetryableJobError, match="timed out"):
        await client.analyze_layout(b"%PDF-1.4")


@pytest.mark.asyncio
async def test_client_maps_rate_limit_to_retryable() -> None:
    response = SimpleNamespace(reason="Too Many Requests", status_code=429)
    poller = AsyncMock()
    poller.result.side_effect = HttpResponseError(response=response)
    sdk = AsyncMock()
    sdk.begin_analyze_document.return_value = poller
    client = AzureDocumentClient(Settings(), sdk_client=sdk)

    with pytest.raises(RetryableJobError):
        await client.analyze_layout(b"%PDF-1.4")


@pytest.mark.asyncio
async def test_client_maps_unauthorized_to_permanent() -> None:
    response = SimpleNamespace(reason="Unauthorized", status_code=401)
    poller = AsyncMock()
    poller.result.side_effect = HttpResponseError(response=response)
    sdk = AsyncMock()
    sdk.begin_analyze_document.return_value = poller
    client = AzureDocumentClient(Settings(), sdk_client=sdk)

    with pytest.raises(PermanentJobError):
        await client.analyze_layout(b"%PDF-1.4")


@pytest.mark.asyncio
async def test_client_maps_network_error_to_retryable() -> None:
    poller = AsyncMock()
    sdk = AsyncMock()
    sdk.begin_analyze_document.side_effect = ServiceRequestError("connection reset")
    sdk.begin_analyze_document.return_value = poller
    client = AzureDocumentClient(Settings(), sdk_client=sdk)

    with pytest.raises(RetryableJobError):
        await client.analyze_layout(b"%PDF-1.4")


@pytest.mark.asyncio
async def test_client_empty_bytes_are_permanent() -> None:
    client = AzureDocumentClient(Settings(), sdk_client=AsyncMock())

    with pytest.raises(PermanentJobError):
        await client.analyze_layout(b"")


def test_layout_result_from_analyze_result_skips_incomplete_elements() -> None:
    result = SimpleNamespace(
        pages=[
            SimpleNamespace(
                page_number=1,
                width=8.5,
                height=11.0,
                formulas=[
                    SimpleNamespace(
                        value="x^2",
                        polygon=(1.0, 1.0, 2.0, 1.0, 2.0, 2.0, 1.0, 2.0),
                        confidence=0.3,
                    ),
                    SimpleNamespace(value=None, polygon=(), confidence=0.1),
                ],
            ),
            SimpleNamespace(page_number=2, width=None, height=11.0, formulas=[]),
        ],
        paragraphs=[
            SimpleNamespace(
                content="Hello",
                role=None,
                bounding_regions=[
                    SimpleNamespace(
                        page_number=1, polygon=(1.0, 3.0, 4.0, 3.0, 4.0, 4.0, 1.0, 4.0)
                    )
                ],
            ),
            SimpleNamespace(content="No box", role=None, bounding_regions=[]),
        ],
        tables=[
            SimpleNamespace(
                cells=[SimpleNamespace(content="A"), SimpleNamespace(content="B")],
                bounding_regions=[
                    SimpleNamespace(
                        page_number=1, polygon=(1.0, 5.0, 3.0, 5.0, 3.0, 6.0, 1.0, 6.0)
                    )
                ],
            )
        ],
        figures=[
            SimpleNamespace(
                caption=SimpleNamespace(content="Fig 1"),
                bounding_regions=[
                    SimpleNamespace(
                        page_number=1, polygon=(1.0, 7.0, 2.0, 7.0, 2.0, 8.0, 1.0, 8.0)
                    )
                ],
            )
        ],
    )

    mapped = layout_result_from_analyze_result(result)

    assert len(mapped.pages) == 1
    kinds = {region.kind for region in mapped.regions}
    assert kinds == {"text", "formula", "table", "image"}
    assert any(region.confidence == 0.3 for region in mapped.regions)
    assert all(
        not type(region).__module__.startswith("azure.") for region in mapped.regions
    )


def test_layout_result_keeps_formula_without_latex_value() -> None:
    result = SimpleNamespace(
        pages=[
            SimpleNamespace(
                page_number=1,
                width=8.5,
                height=11.0,
                formulas=[
                    SimpleNamespace(
                        value=None,
                        polygon=(1.0, 1.0, 2.0, 1.0, 2.0, 2.0, 1.0, 2.0),
                        confidence=0.4,
                    ),
                    SimpleNamespace(
                        value="   ",
                        polygon=(3.0, 1.0, 4.0, 1.0, 4.0, 2.0, 3.0, 2.0),
                        confidence=0.5,
                    ),
                    SimpleNamespace(value="x^2", polygon=(), confidence=0.9),
                ],
            )
        ],
        paragraphs=[],
        tables=[],
        figures=[],
    )

    mapped = layout_result_from_analyze_result(result)

    formulas = [region for region in mapped.regions if region.kind == "formula"]
    assert len(formulas) == 2
    assert all(region.text is None for region in formulas)
    assert {region.confidence for region in formulas} == {0.4, 0.5}


@pytest.mark.asyncio
async def test_formula_region_without_text_still_extracts_block() -> None:
    client = AsyncMock()
    client.analyze_layout.return_value = AzureLayoutResult(
        pages=(AzureLayoutPage(page_number=1, width=8.5, height=11.0),),
        regions=(
            AzureLayoutRegion(
                kind="formula",
                page_number=1,
                text=None,
                polygon=(1.0, 2.5, 3.0, 2.5, 3.0, 3.0, 1.0, 3.0),
                confidence=0.2,
            ),
        ),
    )
    extractor = AzureLayoutExtractor(client)
    result = await extractor.extract(_source(), _preview())

    assert len(result.blocks) == 1
    block = result.blocks[0]
    assert block.kind == BlockType.FORMULA
    assert block.bbox is not None
    assert block.text is None
    assert block.candidate is not None
    assert block.candidate.source == CandidateSource.AZURE
    assert block.candidate.value == "[formula]"


@pytest.mark.asyncio
async def test_region_beyond_preview_page_count_is_skipped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = AsyncMock()
    client.analyze_layout.return_value = AzureLayoutResult(
        pages=(
            AzureLayoutPage(page_number=1, width=8.5, height=11.0),
            AzureLayoutPage(page_number=3, width=8.5, height=11.0),
        ),
        regions=(
            AzureLayoutRegion(
                kind="text",
                page_number=1,
                text="On preview",
                polygon=(1.0, 1.0, 2.0, 1.0, 2.0, 2.0, 1.0, 2.0),
                confidence=0.9,
            ),
            AzureLayoutRegion(
                kind="text",
                page_number=3,
                text="Ghost page",
                polygon=(1.0, 1.0, 2.0, 1.0, 2.0, 2.0, 1.0, 2.0),
                confidence=0.9,
            ),
        ),
    )
    extractor = AzureLayoutExtractor(client)

    with caplog.at_level("WARNING"):
        result = await extractor.extract(_source(), _preview(page_count=2))

    assert len(result.blocks) == 1
    assert result.blocks[0].text == "On preview"
    assert result.blocks[0].page_number == 1
    assert "outside preview pages" in caplog.text


@pytest.mark.asyncio
async def test_client_maps_payload_too_large_to_permanent() -> None:
    response = SimpleNamespace(reason="Payload Too Large", status_code=413)
    poller = AsyncMock()
    poller.result.side_effect = HttpResponseError(response=response)
    sdk = AsyncMock()
    sdk.begin_analyze_document.return_value = poller
    client = AzureDocumentClient(Settings(), sdk_client=sdk)

    with pytest.raises(PermanentJobError, match="too large"):
        await client.analyze_layout(b"%PDF-1.4")


@pytest.mark.asyncio
async def test_client_timeout_covers_initial_azure_request() -> None:
    async def hang(*args: object, **kwargs: object) -> None:
        del args, kwargs
        await asyncio.sleep(10)

    sdk = AsyncMock()
    sdk.begin_analyze_document.side_effect = hang
    client = AzureDocumentClient(Settings(), timeout_seconds=0.05, sdk_client=sdk)

    with pytest.raises(RetryableJobError, match="timed out"):
        await client.analyze_layout(b"%PDF-1.4")


def test_flatten_polygon_accepts_point_objects() -> None:
    assert flatten_polygon([1.0, 2.0, 3.0, 4.0]) == (1.0, 2.0, 3.0, 4.0)
    assert flatten_polygon([{"x": 1, "y": 2}, {"x": 3, "y": 4}]) == (1.0, 2.0, 3.0, 4.0)
    assert flatten_polygon([[1, 2], [3, 4]]) == (1.0, 2.0, 3.0, 4.0)


def test_layout_result_maps_point_style_polygons() -> None:
    result = SimpleNamespace(
        pages=[SimpleNamespace(page_number=1, width=8.5, height=11.0, formulas=[])],
        paragraphs=[
            SimpleNamespace(
                content="Hello",
                role=None,
                bounding_regions=[
                    SimpleNamespace(
                        page_number=1,
                        polygon=[
                            {"x": 1.0, "y": 3.0},
                            {"x": 4.0, "y": 3.0},
                            {"x": 4.0, "y": 4.0},
                            {"x": 1.0, "y": 4.0},
                        ],
                    )
                ],
            )
        ],
        tables=[],
        figures=[],
    )

    mapped = layout_result_from_analyze_result(result)

    assert len(mapped.regions) == 1
    assert mapped.regions[0].polygon == (1.0, 3.0, 4.0, 3.0, 4.0, 4.0, 1.0, 4.0)
