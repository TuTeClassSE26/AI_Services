"""Run a local STEM Visual triage over the independent textbook catalog.

This records pipeline and SVG gate evidence. It cannot award mathematical
acceptance: each catalog oracle still needs an independent per-case check.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import cast

from app.schemas.assignment_generation import QuestionKind, VerificationStatus
from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    SnapshotMcqChoice,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer
from tools.acceptance_visual_contracts import (
    RULE_GROUPS,
    contract_sha256,
    load_contracts,
    rule_ids,
)

CASE_RE = re.compile(
    r"^### (?P<id>T\d{2}-C\d{2}-B\d{2}-L[13]) — L[13]\s*$"
    r"(?P<body>.*?)(?=^### T\d{2}-|^## Bài|^# LỚP|^# Bộ kiểm thử âm tính|\Z)",
    re.MULTILINE | re.DOTALL,
)
ROOT = Path(__file__).resolve().parents[1]
IMPLEMENTATION_FILES = tuple(
    sorted(
        {
            "app/schemas/stem_visual.py",
            "app/services/stem_visual_stages.py",
            "tools/acceptance_visual_contracts.py",
            *(
                path.relative_to(ROOT).as_posix()
                for path in (ROOT / "app/services/stem_visual").rglob("*.py")
            ),
        }
    )
)
REVIEW_FIELDS = (
    "reviewer",
    "revision",
    "oracle_test",
    "reviewed_at",
    "oracle_result",
    "artifact_manifest",
    "review_decision",
    "contract_sha256",
)


def _sha256_file(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def load_reviews(path: Path) -> dict[str, dict[str, str]]:
    """Read human/CI review records keyed by test_id; missing file means none."""
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Review file must map test_id to a review record")
    return data


def review_is_complete(
    record: object,
    root: Path,
    test_id: str | None = None,
    *,
    visual_status: str = VisualStatus.SPEC_GENERATED.value,
    visual_role: str = "none",
    case_sha256: str | None = None,
    contract: dict[str, object] | None = None,
) -> bool:
    """Require a passing oracle, status-specific evidence, and review approval."""
    if not isinstance(record, dict):
        return False
    if any(not str(record.get(field, "")).strip() for field in REVIEW_FIELDS):
        return False
    if record["oracle_result"] != "PASS" or record["review_decision"] != "APPROVED":
        return False
    if (
        contract is None
        or contract.get("review_state") != "reviewed"
        or contract.get("expected_status") != visual_status
        or contract.get("visual_role") != visual_role
    ):
        return False
    contract_hash = contract_sha256(contract)
    if record.get("contract_sha256") != contract_hash:
        return False
    oracle = root / str(record["oracle_test"]).split("::")[0]
    manifest = root / str(record["artifact_manifest"])
    if not oracle.is_file() or not manifest.is_file():
        return False
    try:
        artifacts = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    common_evidence = (
        artifacts.get("test_id") == test_id
        and artifacts.get("revision") == record["revision"]
        and artifacts.get("oracle_result") == "PASS"
        and (case_sha256 is None or artifacts.get("case_sha256") == case_sha256)
        and artifacts.get("contract_sha256") == contract_hash
        and artifacts.get("visual_role") == visual_role
    )
    if not common_evidence:
        return False
    evidence = artifacts.get("contract_evidence")
    if not isinstance(evidence, dict) or set(evidence) != rule_ids(contract):
        return False
    if any(
        not isinstance(item, dict)
        or item.get("result") != "PASS"
        or not str(item.get("method", "")).strip()
        or not str(item.get("note", "")).strip()
        for item in evidence.values()
    ):
        return False
    if visual_status == VisualStatus.NOT_REQUIRED.value:
        return (
            artifacts.get("visual_status") == VisualStatus.NOT_REQUIRED.value
            and not artifacts.get("svg_path")
            and not artifacts.get("svg_sha256")
        )
    if visual_status != VisualStatus.SPEC_GENERATED.value:
        return False
    svg_path = root / str(artifacts.get("svg_path", ""))
    return (
        svg_path.is_file()
        and artifacts.get("svg_sha256")
        == hashlib.sha256(svg_path.read_bytes()).hexdigest()
    )


def load_cases(path: Path) -> list[dict[str, str]]:
    """Read inputs and review oracles while keeping them separate in each case."""
    catalog = path.read_text(encoding="utf-8")
    cases = []
    for match in CASE_RE.finditer(catalog):
        body = match["body"]
        source = re.search(
            r"\*\*Đầu vào[^\n]*\*\*\s*```latex\s*\n(.*?)\n```", body, re.DOTALL
        )
        expectation = re.search(r"\*\*Kỳ vọng tạo hình:\*\*\s*([^\n]+)", body)
        expected_output = re.search(r"\*\*Expected Output:\*\*\s*([^\n]+)", body)
        oracle = re.search(
            r"\*\*Oracle toán học / quy định phải đúng:\*\*\s*([^\n]+)", body
        )
        if any(
            value is None for value in (source, expectation, expected_output, oracle)
        ):
            raise ValueError(f"Incomplete catalog case: {match['id']}")
        assert source is not None
        assert expectation is not None
        assert expected_output is not None
        assert oracle is not None
        cases.append(
            {
                "test_id": match["id"],
                "request": source[1].strip(),
                "figure_expectation": expectation[1].strip(),
                "expected_output": expected_output[1].strip(),
                "oracle": oracle[1].strip(),
            }
        )
    if len({case["test_id"] for case in cases}) != len(cases):
        raise ValueError("Duplicate catalog case ID")
    return cases


def _snapshot(stem: str, sequence: int) -> FinalQuestionSnapshot:
    # Catalog cases are not generated MCQ/TF/Essay snapshots. This synthetic
    # shell exercises visual stages only; it cannot validate question answers.
    draft = FinalQuestionSnapshot(
        job_id="acceptance_catalog_local",
        sequence=sequence,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=(
            SnapshotMcqChoice(label="A", content="placeholder A"),
            SnapshotMcqChoice(label="B", content="placeholder B"),
        ),
        correct_labels=("A",),
        final_answer="placeholder A",
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="temp",
    )
    return draft.model_copy(
        update={"snapshot_hash": compute_canonical_snapshot_hash(draft)}
    )


async def evaluate(
    cases: list[dict[str, str]],
    artifact_dir: Path | None = None,
    contracts: dict[str, dict[str, object]] | None = None,
) -> list[dict[str, object]]:
    """Record supported local stages without declaring textbook acceptance."""
    pipeline = StemVisualPipeline()
    renderer_image = os.getenv("STEM_TEST_RENDERER_IMAGE")
    renderer = TikzSvgRenderer(renderer_image or "sha256:" + "0" * 64)
    verifier = StrictTriangleSvgVerifier()
    rows = []
    for sequence, case in enumerate(cases, start=1):
        case_sha256 = hashlib.sha256(
            json.dumps(case, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        snapshot = _snapshot(case["request"], sequence)
        optional = bool(
            re.search(r"không (?:bắt buộc|cần)", case["figure_expectation"], re.I)
        )
        policy = VisualPolicy.AUTO if optional else VisualPolicy.REQUIRED
        result = await pipeline.run_pipeline(snapshot, policy=policy)
        row: dict[str, object] = {
            "test_id": case["test_id"],
            "case_sha256": case_sha256,
            "policy": policy.value,
            "visual_role": "none",
            "pipeline_status": result.status.value,
            "domain": result.problem_data.domain if result.problem_data else None,
            "template_id": (
                result.problem_data.visual_template if result.problem_data else None
            ),
            "renderer_requested": (
                "tikz_container" if renderer_image else "native_svg_fallback"
            ),
            "detail_code": result.detail_code,
            "gate_reports": {},
            "acceptance": (
                "UNVERIFIED" if result.status == VisualStatus.SPEC_GENERATED else "GAP"
            ),
        }
        contract = (contracts or {}).get(case["test_id"])
        if contract is not None:
            row["contract_sha256"] = contract_sha256(contract)
        if result.status == VisualStatus.NOT_REQUIRED and optional:
            row["acceptance"] = "UNVERIFIED"
        if result.status == VisualStatus.SPEC_GENERATED and result.spec:
            render = renderer.render(result.spec)
            row["renderer_actual"] = render.renderer_engine
            row["render_status"] = render.detail_code or (
                "OK" if render.is_successful else "FAILED"
            )
            if render.is_successful:
                row["svg_sha256"] = hashlib.sha256(render.output_bytes).hexdigest()
                if render.source_tex:
                    row["tex_sha256"] = hashlib.sha256(
                        render.source_tex.encode("utf-8")
                    ).hexdigest()
            if render.is_successful and artifact_dir is not None:
                case_dir = artifact_dir / case["test_id"]
                case_dir.mkdir(parents=True, exist_ok=True)
                svg_path = case_dir / "visual.svg"
                svg_path.write_bytes(render.output_bytes)
                row["svg_path"] = str(svg_path)
                if render.source_tex:
                    tex_path = case_dir / "visual.tex"
                    tex_path.write_text(render.source_tex, encoding="utf-8")
                    row["tex_path"] = str(tex_path)
            if render.is_successful and result.problem_data and result.requirement:
                reports = verifier.verify_output(
                    snapshot,
                    result.problem_data,
                    result.requirement,
                    result.spec,
                    render,
                )
                row["gate_reports"] = {
                    report.gate_id: report.passed for report in reports
                }
                row["gate_findings"] = {
                    report.gate_id: list(report.findings)
                    for report in reports
                    if report.findings
                }
                if (
                    len(reports) != 3
                    or set(cast(dict[str, bool], row["gate_reports"]))
                    != {"G7", "G8", "G9"}
                    or not all(report.passed for report in reports)
                ):
                    row["acceptance"] = "GAP"
            else:
                row["acceptance"] = "GAP"
        if artifact_dir is not None:
            case_dir = artifact_dir / case["test_id"]
            case_dir.mkdir(parents=True, exist_ok=True)
            manifest = {
                "test_id": case["test_id"],
                "case_sha256": case_sha256,
                "contract_sha256": row.get("contract_sha256"),
                "visual_status": result.status.value,
                "visual_role": "none",
                "domain": row["domain"],
                "template_id": row["template_id"],
                "renderer_actual": row.get("renderer_actual"),
                "gate_reports": row["gate_reports"],
                "svg_path": row.get("svg_path"),
                "svg_sha256": row.get("svg_sha256"),
                "tex_path": row.get("tex_path"),
                "tex_sha256": row.get("tex_sha256"),
                "oracle_result": "PENDING",
            }
            manifest_path = case_dir / "manifest.json"
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            row["artifact_manifest"] = str(manifest_path)
        rows.append(row)
    return rows


def apply_reviews(
    rows: list[dict[str, object]],
    reviews: dict[str, dict[str, str]],
    root: Path,
    contracts: dict[str, dict[str, object]] | None = None,
) -> None:
    """Promote UNVERIFIED to PASS only when a complete review record exists."""
    for row in rows:
        contract = (contracts or {}).get(str(row["test_id"]))
        if contract is not None:
            row["contract_sha256"] = contract_sha256(contract)
        record = reviews.get(str(row["test_id"]))
        row["review"] = record
        row["review_gaps"] = (
            [field for field in REVIEW_FIELDS if not str(record.get(field, "")).strip()]
            if isinstance(record, dict)
            else list(REVIEW_FIELDS)
        )
        if contract is None:
            cast(list[str], row["review_gaps"]).append("missing_visual_contract")
        elif contract.get("review_state") != "reviewed":
            cast(list[str], row["review_gaps"]).append("draft_visual_contract")
        if row["acceptance"] == "UNVERIFIED" and review_is_complete(
            record,
            root,
            str(row["test_id"]),
            visual_status=str(
                row.get("pipeline_status", VisualStatus.SPEC_GENERATED.value)
            ),
            visual_role=str(row.get("visual_role", "none")),
            case_sha256=str(row["case_sha256"]) if "case_sha256" in row else None,
            contract=contract,
        ):
            row["acceptance"] = "PASS"
        elif row["acceptance"] == "UNVERIFIED" and not row["review_gaps"]:
            row["review_gaps"] = ["invalid_or_stale_manifest"]


def apply_findings(
    rows: list[dict[str, object]], findings: dict[str, dict[str, str]]
) -> None:
    """Keep a confirmed visual failure tied to the exact rendered SVG bytes."""
    for row in rows:
        finding = findings.get(str(row["test_id"]))
        if finding is None:
            continue
        if row.get("svg_sha256") == finding.get("svg_sha256"):
            row["accuracy_finding"] = finding["reason"]
            row["acceptance"] = "GAP"
        else:
            row["accuracy_finding_stale"] = True


def write_review_index(
    cases: list[dict[str, str]],
    rows: list[dict[str, object]],
    artifact_dir: Path,
    contracts: dict[str, dict[str, object]] | None = None,
) -> Path:
    """Write a local visual review page without feeding oracles to the pipeline."""
    by_id = {case["test_id"]: case for case in cases}
    cards = []
    for row in rows:
        test_id = str(row["test_id"])
        case = by_id[test_id]
        safe_id = html.escape(test_id)
        visual = (
            f'<img src="{safe_id}/visual.svg" alt="Hình {safe_id}">'
            if row.get("svg_path")
            else "<p>Không có hình.</p>"
        )
        finding = (
            f"<p><strong>Accuracy finding:</strong> "
            f"{html.escape(str(row['accuracy_finding']))}</p>"
            if row.get("accuracy_finding")
            else ""
        )
        contract = (contracts or {}).get(test_id)
        checklist = ""
        if contract is not None:
            sections = []
            for group in RULE_GROUPS:
                rules = cast(list[dict[str, str]], contract[group])
                items = "".join(
                    f"<li><strong>{html.escape(rule['id'])}</strong> "
                    f"{html.escape(rule['description'])}</li>"
                    for rule in rules
                )
                sections.append(f"<h3>{html.escape(group)}</h3><ul>{items}</ul>")
            checklist = (
                "<details><summary>Visual Contract "
                f"{html.escape(str(contract['version']))} · "
                f"{html.escape(str(contract['review_state']))}</summary>"
                f"<p><strong>Contract SHA-256:</strong> "
                f"{contract_sha256(contract)}</p>" + "".join(sections) + "</details>"
            )
        tex_link = (
            f'<a href="{safe_id}/visual.tex">TikZ source</a> · '
            if row.get("tex_path")
            else ""
        )
        cards.append(
            f"<article><h2>{safe_id} · {html.escape(str(row['acceptance']))}</h2>"
            f"<p><strong>Input:</strong> {html.escape(case['request'])}</p>"
            f"<p><strong>Expected:</strong> {html.escape(case['expected_output'])}</p>"
            f"<p><strong>Oracle:</strong> {html.escape(case['oracle'])}</p>"
            f"<p><strong>Domain:</strong> {html.escape(str(row.get('domain')))}; "
            f"<strong>Template:</strong> {html.escape(str(row.get('template_id')))}; "
            f"<strong>Gates:</strong> {html.escape(str(row.get('gate_reports')))}</p>"
            f"<p><strong>Review gaps:</strong> "
            f"{html.escape(', '.join(cast(list[str], row.get('review_gaps', []))))}</p>"
            f"{finding}{checklist}{visual}<p>{tex_link}"
            f'<a href="{safe_id}/manifest.json">Manifest</a></p></article>'
        )
    page = (
        '<!doctype html><html lang="vi"><meta charset="utf-8">'
        "<title>STEM Visual acceptance review</title>"
        "<style>body{font:16px sans-serif;margin:2rem;background:#eee}"
        "article{background:white;padding:1rem;margin:1rem 0;border:1px solid #aaa}"
        "img{display:block;max-width:100%;max-height:520px;background:white}"
        "p{white-space:pre-wrap}details{margin:1rem 0;padding:.7rem;"
        "border:1px solid #ccc}li{margin:.4rem 0}</style>"
        "<h1>STEM Visual acceptance review</h1>"
        "<p>Oracle chỉ hiển thị để review; mọi manifest mới có oracle_result=PENDING.</p>"
        + "".join(cards)
        + "</html>"
    )
    path = artifact_dir / "index.html"
    path.write_text(page, encoding="utf-8")
    return path


def main() -> None:
    """Run the catalog locally and write a revision-specific triage report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--catalog", type=Path, default=Path("docs/acceptance_catalog.md")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("artifacts/acceptance_catalog_eval.json")
    )
    parser.add_argument("--require-no-gaps", action="store_true")
    parser.add_argument(
        "--reviews", type=Path, default=Path("docs/acceptance_reviews.json")
    )
    parser.add_argument(
        "--findings", type=Path, default=Path("docs/acceptance_findings.json")
    )
    parser.add_argument(
        "--contracts", type=Path, default=Path("docs/acceptance_visual_contracts.json")
    )
    parser.add_argument("--require-tikz", action="store_true")
    parser.add_argument("--artifact-dir", type=Path)
    args = parser.parse_args()
    cases = load_cases(args.catalog)
    contracts = load_contracts(args.contracts)
    unknown_ids = set(contracts) - {case["test_id"] for case in cases}
    if unknown_ids:
        raise ValueError(f"Contracts reference unknown cases: {sorted(unknown_ids)}")
    rows = asyncio.run(evaluate(cases, args.artifact_dir, contracts))
    findings = load_reviews(args.findings)
    apply_findings(rows, findings)
    apply_reviews(rows, load_reviews(args.reviews), Path.cwd(), contracts)
    review_index = (
        write_review_index(cases, rows, args.artifact_dir, contracts)
        if args.artifact_dir is not None
        else None
    )
    report = {
        "catalog": str(args.catalog),
        "catalog_sha256": hashlib.sha256(args.catalog.read_bytes()).hexdigest(),
        "contracts_sha256": hashlib.sha256(args.contracts.read_bytes()).hexdigest(),
        "findings_sha256": _sha256_file(args.findings),
        "reviews_sha256": _sha256_file(args.reviews),
        "renderer_image_id": os.getenv("STEM_TEST_RENDERER_IMAGE"),
        "contract_count": len(contracts),
        "reviewed_contract_count": sum(
            contract["review_state"] == "reviewed" for contract in contracts.values()
        ),
        "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "implementation_file_sha256": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in IMPLEMENTATION_FILES
        },
        "case_count": len(rows),
        "review_index": str(review_index) if review_index is not None else None,
        "pipeline_status_counts": dict(Counter(row["pipeline_status"] for row in rows)),
        "acceptance_counts": dict(Counter(row["acceptance"] for row in rows)),
        "confirmed_accuracy_gap_count": sum("accuracy_finding" in row for row in rows),
        "review_gap_counts": dict(
            Counter(gap for row in rows for gap in cast(list[str], row["review_gaps"]))
        ),
        "renderer_engine_counts": dict(
            Counter(
                str(row["renderer_actual"])
                for row in rows
                if row.get("renderer_actual")
            )
        ),
        "by_grade": {
            grade: dict(
                Counter(
                    row["pipeline_status"]
                    for row in rows
                    if str(row["test_id"])[1:3] == grade
                )
            )
            for grade in ("10", "11", "12")
        },
        "by_lesson": {
            lesson: dict(
                Counter(
                    row["pipeline_status"]
                    for row in rows
                    if str(row["test_id"]).startswith(lesson)
                )
            )
            for lesson in sorted(
                {str(row["test_id"]).rsplit("-", 1)[0] for row in rows}
            )
        },
        "limitations": [
            "Synthetic MCQ shell; does not assess generated question/reference correctness.",
            "PASS requires per-case passing oracle evidence, saved artifact manifest, and explicit review approval; the evaluator does not execute oracle tests.",
            "No Backend/Frontend approval or publish integration.",
            "Native SVG mode does not compile TikZ. Check renderer_actual for TikZ fallback.",
            "Rendered bytes and optional TikZ source require --artifact-dir.",
        ],
        "cases": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                key: report[key]
                for key in (
                    "case_count",
                    "pipeline_status_counts",
                    "renderer_engine_counts",
                    "acceptance_counts",
                    "confirmed_accuracy_gap_count",
                    "review_gap_counts",
                )
            },
            ensure_ascii=False,
        )
    )
    if args.require_tikz and any(
        row.get("renderer_actual") != "tikz_dvisvgm"
        for row in rows
        if row["pipeline_status"] == VisualStatus.SPEC_GENERATED.value
    ):
        raise SystemExit(
            "TikZ acceptance gate failed: at least one render used fallback or failed"
        )
    if args.require_no_gaps and any(row["acceptance"] != "PASS" for row in rows):
        raise SystemExit(
            "Catalog acceptance gate failed: GAP or UNVERIFIED cases remain"
        )


if __name__ == "__main__":
    main()
