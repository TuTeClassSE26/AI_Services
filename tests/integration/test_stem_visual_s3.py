"""Opt-in disposable local MinIO test; never uses deployment credentials/buckets."""

import asyncio
import os
import subprocess
from uuid import uuid4

import boto3
import pytest
from app.clients.s3_client import S3Client
from app.core.config import Settings
from app.services.stem_visual.production import ProductionVisualExecutor
from app.services.stem_visual.shared_store import SharedVisualStore
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_production_contract import request


@pytest.mark.requires_providers
@pytest.mark.asyncio
async def test_local_s3_conditional_commit_and_replay():
    image = os.environ.get("STEM_TEST_RENDERER_IMAGE")
    storage_image = os.environ.get("STEM_TEST_MINIO_IMAGE")
    if not image or not storage_image:
        pytest.skip("Set immutable STEM_TEST_RENDERER_IMAGE and STEM_TEST_MINIO_IMAGE")
    name = "stem-s3-test-" + uuid4().hex
    try:
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                name,
                "--memory=512m",
                "-p",
                "127.0.0.1::9000",
                "--tmpfs=/data:rw,size=256m",
                "-e",
                "MINIO_ROOT_USER=stem-test",
                "-e",
                "MINIO_ROOT_PASSWORD=local-fixture-only",
                storage_image,
                "server",
                "/data",
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        endpoint = (
            "http://"
            + subprocess.check_output(
                ["docker", "port", name, "9000/tcp"], text=True
            ).strip()
        )
        client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id="stem-test",
            aws_secret_access_key="local-fixture-only",
            region_name="us-east-1",
        )
        for _ in range(30):
            try:
                client.create_bucket(Bucket="stem-fixtures")
                break
            except Exception:
                await asyncio.sleep(0.5)
        else:
            pytest.fail("Local MinIO did not become ready")
        settings = Settings(
            _env_file=None,
            aws_access_key_id="stem-test",
            aws_secret_access_key="local-fixture-only",
            aws_session_token=None,
            aws_region="us-east-1",
            aws_s3_bucket="stem-fixtures",
            aws_s3_endpoint_url=endpoint,
        )
        storage = S3Client(settings)
        assert await storage.put_object_if_absent(
            "stem-visual/conditional.json", b"first", "application/json"
        )
        assert not await storage.put_object_if_absent(
            "stem-visual/conditional.json", b"second", "application/json"
        )
        assert await storage.get_object("stem-visual/conditional.json") == b"first"
        shared = SharedVisualStore(storage)
        job = await request(shared)
        executor = ProductionVisualExecutor(shared, TikzSvgRenderer(image))
        route, event = await executor.execute(job)
        assert route.endswith("completed"), event
        await shared.read(event.manifest_ref, job)
        replay = await ProductionVisualExecutor(shared, TikzSvgRenderer(image)).execute(
            job
        )
        assert replay[1].model_dump_json() == event.model_dump_json()
    finally:
        subprocess.run(
            ["docker", "rm", "-f", name], capture_output=True, timeout=15, check=False
        )
