"""The catalog gate must never promote a case without complete review evidence."""

import hashlib
import json
from pathlib import Path

from tools.acceptance_catalog_eval import apply_reviews, review_is_complete
from tools.acceptance_visual_contracts import contract_sha256

CONTRACT = {
    "test_id": "T-1",
    "version": "1",
    "review_state": "reviewed",
    "visual_role": "none",
    "expected_status": "SPEC_GENERATED",
    "must_render": [{"id": "V01", "description": "Required visual"}],
    "must_hold": [{"id": "H01", "description": "Correct relation"}],
    "must_not_reveal": [{"id": "N01", "description": "No answer leak"}],
}


def _evidence():
    return {
        rule_id: {"result": "PASS", "method": "SVG inspection", "note": "Verified"}
        for rule_id in ("V01", "H01", "N01")
    }


def _row(acceptance="UNVERIFIED"):
    return {"test_id": "T-1", "acceptance": acceptance}


def _record(**overrides):
    base = {
        "reviewer": "teacher-a",
        "revision": "abc1234",
        "oracle_test": "tests/unit/services/stem_visual/test_catalog_linear_region_oracles.py",
        "reviewed_at": "2026-10-23",
        "oracle_result": "PASS",
        "artifact_manifest": "artifacts/T-1.json",
        "review_decision": "APPROVED",
        "contract_sha256": contract_sha256(CONTRACT),
    }
    return {**base, **overrides}


def test_complete_record_promotes_unverified(tmp_path):
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "artifacts/visual.svg").write_bytes(b"<svg/>")
    (tmp_path / "artifacts/T-1.json").write_text(
        json.dumps(
            {
                "test_id": "T-1",
                "revision": "abc1234",
                "svg_path": "artifacts/visual.svg",
                "svg_sha256": hashlib.sha256(b"<svg/>").hexdigest(),
                "oracle_result": "PASS",
                "visual_role": "none",
                "contract_sha256": contract_sha256(CONTRACT),
                "contract_evidence": _evidence(),
            }
        ),
        encoding="utf-8",
    )
    rows = [_row()]
    record = _record(oracle_test=str(Path.cwd() / _record()["oracle_test"]))
    apply_reviews(rows, {"T-1": record}, tmp_path, {"T-1": CONTRACT})
    assert rows[0]["acceptance"] == "PASS"


def test_not_required_accepts_reviewed_decision_without_svg(tmp_path):
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "artifacts/T-1.json").write_text(
        json.dumps(
            {
                "test_id": "T-1",
                "revision": "abc1234",
                "oracle_result": "PASS",
                "visual_status": "NOT_REQUIRED",
                "visual_role": "none",
                "contract_sha256": contract_sha256(
                    {**CONTRACT, "expected_status": "NOT_REQUIRED", "must_render": []}
                ),
                "contract_evidence": {
                    key: value for key, value in _evidence().items() if key != "V01"
                },
            }
        ),
        encoding="utf-8",
    )
    rows = [{**_row(), "pipeline_status": "NOT_REQUIRED"}]
    contract = {**CONTRACT, "expected_status": "NOT_REQUIRED", "must_render": []}
    record = _record(
        oracle_test=str(Path.cwd() / _record()["oracle_test"]),
        contract_sha256=contract_sha256(contract),
    )
    apply_reviews(rows, {"T-1": record}, tmp_path, {"T-1": contract})
    assert rows[0]["acceptance"] == "PASS"


def test_changed_contract_cannot_reuse_review(tmp_path):
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "artifacts/visual.svg").write_bytes(b"<svg/>")
    (tmp_path / "artifacts/T-1.json").write_text(
        json.dumps(
            {
                "test_id": "T-1",
                "revision": "abc1234",
                "svg_path": "artifacts/visual.svg",
                "svg_sha256": hashlib.sha256(b"<svg/>").hexdigest(),
                "oracle_result": "PASS",
                "visual_role": "none",
                "contract_sha256": contract_sha256(CONTRACT),
                "contract_evidence": _evidence(),
            }
        ),
        encoding="utf-8",
    )
    changed = {**CONTRACT, "version": "2"}
    record = _record(oracle_test=str(Path.cwd() / _record()["oracle_test"]))
    rows = [_row()]
    apply_reviews(rows, {"T-1": record}, tmp_path, {"T-1": changed})
    assert rows[0]["acceptance"] == "UNVERIFIED"


def test_missing_rule_evidence_cannot_pass(tmp_path):
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "artifacts/visual.svg").write_bytes(b"<svg/>")
    (tmp_path / "artifacts/T-1.json").write_text(
        json.dumps(
            {
                "test_id": "T-1",
                "revision": "abc1234",
                "svg_path": "artifacts/visual.svg",
                "svg_sha256": hashlib.sha256(b"<svg/>").hexdigest(),
                "oracle_result": "PASS",
                "visual_role": "none",
                "contract_sha256": contract_sha256(CONTRACT),
                "contract_evidence": {"V01": _evidence()["V01"]},
            }
        ),
        encoding="utf-8",
    )
    rows = [_row()]
    record = _record(oracle_test=str(Path.cwd() / _record()["oracle_test"]))
    apply_reviews(rows, {"T-1": record}, tmp_path, {"T-1": CONTRACT})
    assert rows[0]["acceptance"] == "UNVERIFIED"


def test_contract_for_figure_data_cannot_approve_synthetic_stem(tmp_path):
    contract = {**CONTRACT, "visual_role": "data"}
    record = _record(contract_sha256=contract_sha256(contract))
    assert not review_is_complete(
        record,
        tmp_path,
        "T-1",
        visual_role="none",
        contract=contract,
    )


def test_not_required_review_rejects_svg_artifact(tmp_path):
    (tmp_path / "artifacts").mkdir()
    contract = {**CONTRACT, "expected_status": "NOT_REQUIRED", "must_render": []}
    (tmp_path / "artifacts/T-1.json").write_text(
        json.dumps(
            {
                "test_id": "T-1",
                "revision": "abc1234",
                "oracle_result": "PASS",
                "visual_status": "NOT_REQUIRED",
                "visual_role": "none",
                "contract_sha256": contract_sha256(contract),
                "contract_evidence": {
                    key: value for key, value in _evidence().items() if key != "V01"
                },
                "svg_path": "artifacts/unexpected.svg",
            }
        ),
        encoding="utf-8",
    )
    record = _record(
        oracle_test=str(Path.cwd() / _record()["oracle_test"]),
        contract_sha256=contract_sha256(contract),
    )
    rows = [{**_row(), "pipeline_status": "NOT_REQUIRED"}]
    apply_reviews(rows, {"T-1": record}, tmp_path, {"T-1": contract})
    assert rows[0]["acceptance"] == "UNVERIFIED"


def test_complete_evidence_cannot_approve_draft_contract(tmp_path):
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "artifacts/visual.svg").write_bytes(b"<svg/>")
    draft = {**CONTRACT, "review_state": "draft"}
    (tmp_path / "artifacts/T-1.json").write_text(
        json.dumps(
            {
                "test_id": "T-1",
                "revision": "abc1234",
                "oracle_result": "PASS",
                "visual_role": "none",
                "contract_sha256": contract_sha256(draft),
                "contract_evidence": _evidence(),
                "svg_path": "artifacts/visual.svg",
                "svg_sha256": hashlib.sha256(b"<svg/>").hexdigest(),
            }
        ),
        encoding="utf-8",
    )
    record = _record(
        oracle_test=str(Path.cwd() / _record()["oracle_test"]),
        contract_sha256=contract_sha256(draft),
    )
    rows = [_row()]
    apply_reviews(rows, {"T-1": record}, tmp_path, {"T-1": draft})
    assert rows[0]["acceptance"] == "UNVERIFIED"
    assert "draft_visual_contract" in rows[0]["review_gaps"]


def test_not_required_rejects_svg_only_manifest(tmp_path):
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "artifacts/T-1.json").write_text(
        json.dumps(
            {
                "test_id": "T-1",
                "revision": "abc1234",
                "oracle_result": "PASS",
                "svg_path": "artifacts/visual.svg",
            }
        ),
        encoding="utf-8",
    )
    rows = [{**_row(), "pipeline_status": "NOT_REQUIRED"}]
    record = _record(oracle_test=str(Path.cwd() / _record()["oracle_test"]))
    apply_reviews(rows, {"T-1": record}, tmp_path)
    assert rows[0]["acceptance"] == "UNVERIFIED"


def test_changed_catalog_case_cannot_reuse_review(tmp_path):
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "artifacts/T-1.json").write_text(
        json.dumps(
            {
                "test_id": "T-1",
                "revision": "abc1234",
                "oracle_result": "PASS",
                "visual_status": "NOT_REQUIRED",
                "case_sha256": "old",
            }
        ),
        encoding="utf-8",
    )
    rows = [{**_row(), "pipeline_status": "NOT_REQUIRED", "case_sha256": "new"}]
    record = _record(oracle_test=str(Path.cwd() / _record()["oracle_test"]))
    apply_reviews(rows, {"T-1": record}, tmp_path)
    assert rows[0]["acceptance"] == "UNVERIFIED"


def test_missing_reviewer_does_not_promote():
    rows = [_row()]
    apply_reviews(rows, {"T-1": _record(reviewer="  ")}, Path.cwd())
    assert rows[0]["acceptance"] == "UNVERIFIED"
    assert "reviewer" in rows[0]["review_gaps"]


def test_nonexistent_oracle_test_does_not_promote():
    assert not review_is_complete(_record(oracle_test="tests/nope.py"), Path.cwd())


def test_no_record_does_not_promote():
    rows = [_row()]
    apply_reviews(rows, {}, Path.cwd())
    assert rows[0]["acceptance"] == "UNVERIFIED"


def test_gap_is_never_promoted_even_with_a_record():
    rows = [_row("GAP")]
    apply_reviews(rows, {"T-1": _record()}, Path.cwd())
    assert rows[0]["acceptance"] == "GAP"


def test_existing_oracle_file_alone_does_not_promote():
    rows = [_row()]
    record = _record(artifact_manifest="", review_decision="")
    apply_reviews(rows, {"T-1": record}, Path.cwd())
    assert rows[0]["acceptance"] == "UNVERIFIED"
