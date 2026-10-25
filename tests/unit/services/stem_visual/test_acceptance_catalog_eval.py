"""Catalog ingestion contract for the local visual acceptance run."""

import json
import re
from pathlib import Path

import pytest
from tools.acceptance_catalog_eval import (
    IMPLEMENTATION_FILES,
    apply_findings,
    evaluate,
    load_cases,
    write_review_index,
)
from tools.acceptance_visual_contracts import contract_sha256, load_contracts


def test_catalog_loads_all_distinct_l1_l3_requests_without_oracles():
    """Keep textbook expected answers out of the tested request."""
    cases = load_cases(Path("docs/acceptance_catalog.md"))
    assert len(cases) == 158
    assert len({case["test_id"] for case in cases}) == 158
    assert {case["test_id"][-2:] for case in cases} == {"L1", "L3"}
    assert all(
        case["request"] and "Oracle toán học" not in case["request"] for case in cases
    )
    assert all(case["figure_expectation"] for case in cases)


def test_report_fingerprint_includes_every_visual_module():
    modules = {
        path.as_posix() for path in Path("app/services/stem_visual").rglob("*.py")
    }
    assert modules <= set(IMPLEMENTATION_FILES)
    assert "app/services/stem_visual_stages.py" in IMPLEMENTATION_FILES


def test_contract_inventory_covers_catalog_without_approving_drafts():
    contracts = load_contracts(Path("docs/acceptance_visual_contracts.json"))
    catalog_ids = {
        case["test_id"] for case in load_cases(Path("docs/acceptance_catalog.md"))
    }
    assert len(contracts) == 158
    assert set(contracts) == catalog_ids
    assert (
        sum(contract["review_state"] == "reviewed" for contract in contracts.values())
        == 15
    )
    assert (
        sum(
            contract["expected_status"] == "NOT_REQUIRED"
            for contract in contracts.values()
        )
        == 4
    )
    assert all(len(contract_sha256(contract)) == 64 for contract in contracts.values())
    assert all(
        len(contract["must_render"]) >= 2
        for contract in contracts.values()
        if contract["review_state"] == "reviewed"
        and contract["expected_status"] == "SPEC_GENERATED"
    )


def test_contract_loader_rejects_duplicate_rule_ids(tmp_path):
    contract = load_contracts(Path("docs/acceptance_visual_contracts.json"))[
        "T10-C01-B02-L1"
    ]
    contract["must_hold"][0]["id"] = contract["must_render"][0]["id"]
    path = tmp_path / "contracts.json"
    path.write_text(json.dumps({contract["test_id"]: contract}), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate rule"):
        load_contracts(path)


@pytest.mark.asyncio
async def test_evidence_pack_covers_visual_and_not_required_cases(tmp_path):
    cases = {
        case["test_id"]: case for case in load_cases(Path("docs/acceptance_catalog.md"))
    }
    selected = [cases["T10-C01-B01-L1"], cases["T10-C01-B02-L1"]]
    rows = await evaluate(selected, tmp_path)
    assert {row["test_id"] for row in rows} == {case["test_id"] for case in selected}
    for row in rows:
        manifest = json.loads(
            Path(row["artifact_manifest"]).read_text(encoding="utf-8")
        )
        assert manifest["test_id"] == row["test_id"]
        assert manifest["visual_status"] == row["pipeline_status"]
        assert manifest["oracle_result"] == "PENDING"
    assert rows[0]["pipeline_status"] == "NOT_REQUIRED"
    assert rows[1]["svg_sha256"]
    contracts = load_contracts(Path("docs/acceptance_visual_contracts.json"))
    index_path = write_review_index(selected, rows, tmp_path, contracts)
    index = index_path.read_text(encoding="utf-8")
    assert "T10-C01-B01-L1" in index
    assert "T10-C01-B02-L1/visual.svg" in index
    assert selected[1]["oracle"] in index
    assert "Visual Contract" in index
    assert "V02" in index


def test_accuracy_finding_applies_only_to_exact_render_hash():
    findings = {"T-1": {"svg_sha256": "old", "reason": "Wrong branch labels"}}
    matching = [{"test_id": "T-1", "svg_sha256": "old", "acceptance": "UNVERIFIED"}]
    apply_findings(matching, findings)
    assert matching[0]["acceptance"] == "GAP"
    assert matching[0]["accuracy_finding"] == "Wrong branch labels"

    changed = [{"test_id": "T-1", "svg_sha256": "new", "acceptance": "UNVERIFIED"}]
    apply_findings(changed, findings)
    assert changed[0]["acceptance"] == "UNVERIFIED"
    assert changed[0]["accuracy_finding_stale"] is True


def test_accuracy_findings_reference_catalog_cases_and_exact_svg_hashes():
    catalog_ids = {
        case["test_id"] for case in load_cases(Path("docs/acceptance_catalog.md"))
    }
    findings = json.loads(
        Path("docs/acceptance_findings.json").read_text(encoding="utf-8")
    )
    assert set(findings) <= catalog_ids
    assert all(
        re.fullmatch(r"[0-9a-f]{64}", finding["svg_sha256"])
        and finding["reason"].strip()
        for finding in findings.values()
    )
