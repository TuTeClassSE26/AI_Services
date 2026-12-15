"""Backend golden vectors, strict wire shapes, immutable recovery and shared artifacts."""

import hashlib
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree as ET

import pytest
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.stem_visual import VisualGenerationCompleted, VisualGenerationRequested
from app.services.stem_visual.font_profile import FONT_FAMILY, embedded_font_css
from app.services.stem_visual.native_svg_renderer import NativeSvgRenderer
from app.services.stem_visual.production import ProductionVisualExecutor, wire_dict
from app.services.stem_visual.renderer import TrustedSvgRenderer
from app.services.stem_visual.shared_store import SharedVisualStore
from app.services.stem_visual.wire_profile import (
    PROFILE_ID,
    canonical_bytes,
    canonical_hash,
    load_wire,
)


class FixtureRenderer:
    """Deterministic compiled-subset fixture; actual container has a separate test."""

    def render(self, spec):
        baseline = TrustedSvgRenderer().render(spec)
        root = ET.fromstring(baseline.output_bytes)
        root.attrib.pop("style", None)
        for node in list(root):
            tag = node.tag.rsplit("}", 1)[-1]
            if tag == "defs":
                root.remove(node)
                continue
            node.attrib.pop("class", None)
            if tag in ("line", "path"):
                node.set("stroke", "black")
                node.set("stroke-width", "1.5")
                node.set("fill", "none")
            else:
                node.set("fill", "black")
            if tag == "text":
                node.set("font-family", FONT_FAMILY)
                node.set("font-size", "18")
        definitions = ET.Element("{http://www.w3.org/2000/svg}defs")
        style = ET.SubElement(
            definitions, "{http://www.w3.org/2000/svg}style", {"type": "text/css"}
        )
        style.text = embedded_font_css()
        root.insert(0, definitions)
        return replace(
            baseline,
            output_bytes=ET.tostring(root, encoding="utf-8"),
        )


class MemoryStorage:
    def __init__(self):
        self.objects = {}

    async def get_object(self, key):
        return self.objects[key]

    async def get_object_if_exists(self, key):
        return self.objects.get(key)

    async def put_object_if_absent(self, key, content, content_type):
        if key in self.objects:
            return False
        self.objects[key] = content
        return True


async def request(shared, **question):
    binding = dict(
        schema_version=2,
        operation_id=uuid4(),
        assignment_job_id=uuid4(),
        source_sequence=7,
        question_id=uuid4(),
        question_version=3,
        visual_id=str(uuid4()),
        visual_version=9,
        snapshot_hash_profile=PROFILE_ID,
        idempotency_key="reserved-operation",
        visual_policy="required",
        deadline_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    raw = {
        "jobId": str(binding["assignment_job_id"]),
        "sequence": 7,
        "backendQuestionId": str(binding["question_id"]),
        "questionVersion": 3,
        "questionType": "mcq",
        "stem": "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC.",
        "choices": [
            {"label": "A", "content": "5 cm"},
            {"label": "B", "content": "6 cm"},
        ],
        "correctLabels": ["A"],
        "statements": [],
        "solutionMethod": None,
        "finalAnswer": "",
        "solution": "BC = 5 cm",
        "verificationStatus": "passed",
        "rejectReasons": [],
        **question,
    }
    raw["snapshotHash"] = canonical_hash(raw)
    ref = await shared.commit(
        f"stem-visual/snapshots/{binding['question_id']}/3/snapshot.json",
        canonical_bytes(raw),
        "application/json",
    )
    return VisualGenerationRequested(
        **binding, question_snapshot_hash=raw["snapshotHash"], snapshot_artifact_ref=ref
    )


def test_shared_csharp_golden_vectors():
    fixtures = load_wire(
        Path("tests/fixtures/stem_visual_golden_vectors.json").read_bytes()
    )
    for fixture in fixtures:
        assert canonical_bytes(fixture["input"]).decode() == fixture["canonical"]
        assert canonical_hash(fixture["input"]) == fixture["sha256"]


@pytest.mark.parametrize(
    "raw",
    [
        b'{"a":1,"a":2}',
        b'{"a":NaN}',
        b'{"a":1e-29}',
        b'{"a":9007199254740992}',
        b'{"a":0.12345678901234567890123456789}',
    ],
)
def test_profile_rejects_lossy_duplicate_or_nonfinite_input(raw):
    with pytest.raises(ValueError):
        canonical_bytes(load_wire(raw))


@pytest.mark.asyncio
async def test_full_v2_manifest_and_replay_survive_new_executor():
    storage = MemoryStorage()
    shared = SharedVisualStore(storage)
    job = await request(shared)
    route, event = await ProductionVisualExecutor(shared, FixtureRenderer()).execute(
        job
    )
    assert isinstance(event, VisualGenerationCompleted), event
    assert event.manifest_ref is not None
    manifest = load_wire(await shared.read(event.manifest_ref, job))
    assert manifest == wire_dict(event.manifest)
    assert manifest["schemaVersion"] == 2
    assert manifest["operationId"] == str(job.operation_id)
    assert manifest["snapshotHashProfile"] == PROFILE_ID
    assert manifest["snapshotRef"] == wire_dict(job.snapshot_artifact_ref)
    audit = load_wire(await shared.read(event.manifest.audit_ref, job))
    assert audit["visualFamilies"] == ["G1"]
    for key, hash_name in (
        ("problemRef", "problemHash"),
        ("requirementRef", "requirementHash"),
        ("specRef", "specHash"),
    ):
        from app.schemas.stem_visual import ArtifactRef

        data = await shared.read(ArtifactRef.model_validate(manifest[key]), job)
        assert canonical_hash(load_wire(data)) == manifest[hash_name]
    for report in manifest["verificationReports"]:
        assert report["operationId"] == str(job.operation_id)
        assert report["ruleCodes"]
        assert report["passed"] is True
    count = len(storage.objects)
    other_route, other_event = await ProductionVisualExecutor(
        shared, FixtureRenderer()
    ).execute(job)
    assert (other_route, other_event.model_dump_json()) == (
        route,
        event.model_dump_json(),
    )
    assert len(storage.objects) == count
    output_key = event.manifest.output_ref.object_key
    storage.objects[output_key] += b"corrupt"
    with pytest.raises(ValueError, match="checksum"):
        await ProductionVisualExecutor(shared, FixtureRenderer()).execute(job)


@pytest.mark.asyncio
async def test_changed_reservation_input_conflicts_and_foreign_ref_blocks():
    shared = SharedVisualStore(MemoryStorage())
    job = await request(shared)
    executor = ProductionVisualExecutor(shared, FixtureRenderer())
    await executor.execute(job)
    with pytest.raises(ValueError, match="conflict"):
        await executor.execute(
            job.model_copy(
                update={
                    "visual_policy": __import__(
                        "app.schemas.stem_visual", fromlist=["VisualPolicy"]
                    ).VisualPolicy.OFF
                }
            )
        )
    other = await request(shared)
    other = other.model_copy(
        update={"snapshot_artifact_ref": job.snapshot_artifact_ref}
    )
    _, failed = await executor.execute(other)
    assert failed.error_code == "VISUAL_INPUT_INVALID"


@pytest.mark.asyncio
async def test_strict_csharp_event_top_level_fields():
    shared = SharedVisualStore(MemoryStorage())
    job = await request(shared)
    _, event = await ProductionVisualExecutor(shared, FixtureRenderer()).execute(job)
    common = {
        "schemaVersion",
        "messageId",
        "jobId",
        "jobType",
        "correlationId",
        "requestedAt",
        "operationId",
        "assignmentJobId",
        "sourceSequence",
        "questionId",
        "questionVersion",
        "questionSnapshotHash",
        "snapshotHashProfile",
        "visualId",
        "visualVersion",
    }
    assert set(wire_dict(event)) == common | {"necessity", "manifest", "manifestRef"}


@pytest.mark.asyncio
async def test_native_renderer_contract():
    shared = SharedVisualStore(MemoryStorage())
    job = await request(shared)
    _, event = await ProductionVisualExecutor(shared, NativeSvgRenderer()).execute(job)
    assert isinstance(event, VisualGenerationCompleted), event
    output = await shared.read(event.manifest.output_ref, job)
    assert hashlib.sha256(output).hexdigest() == event.manifest.output_hash
    fixture_dir = os.environ.get("STEM_SAVE_CONTRACT_FIXTURE_DIR")
    if fixture_dir:
        path = Path(fixture_dir)
        path.mkdir(parents=True, exist_ok=True)
        (path / "output.svg").write_bytes(output)
        (path / "event.json").write_bytes(canonical_bytes(wire_dict(event)))
        (path / "request.json").write_bytes(canonical_bytes(wire_dict(job)))
        for key, value in shared.storage.objects.items():
            local = path / "objects" / key
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_bytes(value)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mutation", ["label", "line", "duplicate", "script", "hidden", "marker"]
)
async def test_tampered_output_never_completed(mutation):
    class CorruptRenderer(FixtureRenderer):
        def render(self, spec):
            result = super().render(spec)
            root = ET.fromstring(result.output_bytes)
            nodes = list(root)
            if mutation == "label":
                next(n for n in nodes if n.tag.endswith("text")).text = "5 cm"
            elif mutation == "line":
                next(n for n in nodes if n.tag.endswith("line")).set("x1", "999")
            elif mutation == "duplicate":
                root.append(
                    ET.fromstring(
                        ET.tostring(next(n for n in nodes if n.tag.endswith("line")))
                    )
                )
            elif mutation == "script":
                ET.SubElement(root, "script").text = "alert(1)"
            elif mutation == "hidden":
                next(n for n in nodes if n.tag.endswith("text")).set("font-size", "0")
            else:
                next(n for n in nodes if n.tag.endswith("path")).set(
                    "d", "M0 0 L1 1 L2 2"
                )
            return replace(result, output_bytes=ET.tostring(root, encoding="utf-8"))

    shared = SharedVisualStore(MemoryStorage())
    _, event = await ProductionVisualExecutor(shared, CorruptRenderer()).execute(
        await request(shared)
    )
    assert not isinstance(event, VisualGenerationCompleted)
    assert event.failed_stage in {"G7", "G8", "G9"}


@pytest.mark.asyncio
async def test_publish_failure_replays_exact_persisted_terminal_event():
    from unittest.mock import AsyncMock

    from app.services.stem_visual.pipeline import StemVisualPipeline
    from app.workers.handlers.visual_generation_handler import VisualGenerationHandler

    shared = SharedVisualStore(MemoryStorage())
    job = await request(shared)
    publisher = AsyncMock()
    publisher.publish.side_effect = RuntimeError("broker unavailable")
    executor = ProductionVisualExecutor(shared, FixtureRenderer())
    handler = VisualGenerationHandler(
        StemVisualPipeline(), publisher, v2_executor=executor
    )
    with pytest.raises(RuntimeError):
        await handler.handle(job)
    first = publisher.publish.call_args.args[1]
    publisher.publish.side_effect = None
    await handler.handle(job)
    second = publisher.publish.call_args.args[1]
    assert first.model_dump_json() == second.model_dump_json()


@pytest.mark.asyncio
async def test_production_visual_executor_stores_no_render_source():
    shared = SharedVisualStore(MemoryStorage())
    req = await request(shared)
    routing_key, event = await ProductionVisualExecutor(
        shared, NativeSvgRenderer()
    ).execute(req)

    assert isinstance(event, VisualGenerationCompleted)
    assert "sourceRenderRef" not in wire_dict(event.manifest)
    audit_bytes = await shared.read(event.manifest.audit_ref, req)
    audit = load_wire(audit_bytes)
    assert "sourceRenderHash" not in audit
    # Manifests stored by older versions still parse.
    legacy = {**wire_dict(event.manifest), "sourceRenderRef": None}
    assert type(event.manifest).model_validate(legacy) == event.manifest


def essay_question(**checkpoint):
    """An essay item as the generator writes it, with the rubric fields grading added."""
    method = SolutionMethod(
        method_name="Dùng định lí Pythagore",
        is_primary=True,
        checkpoints=[
            SemanticCheckpoint(
                name="Tính BC", expected_outcome="$BC=5$ cm", max_score=1.0
            )
        ],
        common_pitfalls=["Quên lấy căn bậc hai"],
        alternative_methods=[SolutionMethod(method_name="Dùng lượng giác")],
    ).model_dump(mode="json")
    method["checkpoints"][0].update({"gradingNotes": "Chấp nhận 5,0 cm", **checkpoint})
    return {
        "questionType": "essay",
        "choices": [],
        "correctLabels": [],
        "solutionMethod": method,
        "finalAnswer": "$BC=5$ cm",
        "solution": "",
    }


@pytest.mark.asyncio
async def test_essay_rubric_fields_do_not_block_the_figure():
    shared = SharedVisualStore(MemoryStorage())
    job = await request(shared, **essay_question())
    _, event = await ProductionVisualExecutor(shared, FixtureRenderer()).execute(job)
    assert isinstance(event, VisualGenerationCompleted), event


@pytest.mark.asyncio
async def test_essay_generated_without_a_rubric_still_gets_its_figure():
    question = essay_question()
    question["solutionMethod"] = SolutionMethod(is_primary=True).model_dump(mode="json")
    shared = SharedVisualStore(MemoryStorage())
    job = await request(shared, **question)
    _, event = await ProductionVisualExecutor(shared, FixtureRenderer()).execute(job)
    assert isinstance(event, VisualGenerationCompleted), event


@pytest.mark.asyncio
async def test_conflicting_checkpoint_alias_is_still_refused():
    shared = SharedVisualStore(MemoryStorage())
    job = await request(shared, **essay_question(solutionKey="$BC=6$ cm"))
    _, event = await ProductionVisualExecutor(shared, FixtureRenderer()).execute(job)
    assert event.detail_code == "CONFLICTING_CHECKPOINT_ALIAS"
