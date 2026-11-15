"""Unit tests for formula decision annotation (no Azure/GPT)."""

from __future__ import annotations

from uuid import uuid4

from app.schemas.exam_imports import (
    BlockType,
    Candidate,
    CandidateSource,
    DocumentBlock,
)
from app.services.exam_import.formula_decision import (
    annotate_formula_decisions,
    apply_mcq_label_strip,
    false_positive_letter,
    resolve_formula_block,
)


def _formula(
    *candidates: Candidate,
    text: str = "",
) -> DocumentBlock:
    return DocumentBlock(
        block_id=uuid4(),
        page_number=1,
        block_type=BlockType.FORMULA,
        text=text or (candidates[0].value if candidates else ""),
        candidates=list(candidates),
    )


def test_omml_always_locks() -> None:
    block = _formula(
        Candidate(source=CandidateSource.OMML, value=r"\frac{a}{b}"),
        Candidate(source=CandidateSource.AZURE, value="a/b", confidence=0.4),
        Candidate(source=CandidateSource.PIX2TEX, value=r"\frac{a}{c}"),
    )
    decision = resolve_formula_block(
        block,
        nearest_text="Câu 1. Tính",
        conf_high=0.85,
        conf_low=0.5,
        similar_th=0.85,
    )
    assert decision["formula_decision"] == "lock"
    assert decision["chosen_source"] == "omml"
    assert decision["chosen_latex"] == r"\frac{a}{b}"


def test_similar_sources_lock_higher_conf() -> None:
    block = _formula(
        Candidate(source=CandidateSource.AZURE, value="x^2", confidence=0.9),
        Candidate(source=CandidateSource.PIX2TEX, value="x^{2}"),
    )
    decision = resolve_formula_block(
        block,
        nearest_text="",
        conf_high=0.85,
        conf_low=0.5,
        similar_th=0.85,
    )
    assert decision["formula_decision"] == "lock"
    assert decision["chosen_source"] == "azure"


def test_conflict_needs_llm() -> None:
    block = _formula(
        Candidate(source=CandidateSource.AZURE, value="x^2", confidence=0.8),
        Candidate(source=CandidateSource.PIX2TEX, value="x^{2}+1"),
    )
    decision = resolve_formula_block(
        block,
        nearest_text="",
        conf_high=0.85,
        conf_low=0.5,
        similar_th=0.85,
    )
    assert decision["formula_decision"] == "needs_llm"


def test_false_positive_vietnamese_letter() -> None:
    letter = false_positive_letter(
        "y",
        r"\mathbf{y}",
        "Một trạm :formula: tế ghi nhận",
    )
    assert letter == "y"
    block = _formula(
        Candidate(source=CandidateSource.AZURE, value="y", confidence=0.9),
        Candidate(source=CandidateSource.PIX2TEX, value=r"\mathbf{y}"),
    )
    decision = resolve_formula_block(
        block,
        nearest_text="Một trạm :formula: tế ghi nhận",
        conf_high=0.85,
        conf_low=0.5,
        similar_th=0.85,
    )
    assert decision["formula_decision"] == "not_formula"
    assert decision["chosen_latex"] == "y"


def test_mcq_label_strip_locks_value() -> None:
    stripped = apply_mcq_label_strip(
        r"\mathbf{A}=-1",
        "A.-1",
        "C. -2. D. 2.",
    )
    assert stripped is not None
    assert stripped["chosen"] in {"-1", "=-1"} or stripped["chosen"].endswith("-1")
    block = _formula(
        Candidate(source=CandidateSource.AZURE, value=r"\mathbf{A}=-1", confidence=0.7),
        Candidate(source=CandidateSource.PIX2TEX, value="A.-1"),
    )
    decision = resolve_formula_block(
        block,
        nearest_text="B. 0 C. -2. D. 2.",
        conf_high=0.85,
        conf_low=0.5,
        similar_th=0.85,
    )
    assert decision["formula_decision"] == "lock"
    assert "A" not in decision["chosen_latex"] or decision["chosen_latex"].endswith(
        "-1"
    )


def test_annotate_writes_metadata() -> None:
    text = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="Câu 1. Tính :formula:",
    )
    formula = _formula(
        Candidate(source=CandidateSource.AZURE, value="x^2", confidence=0.95),
        Candidate(source=CandidateSource.PIX2TEX, value="x^{2}"),
    )
    annotate_formula_decisions([text, formula])
    assert formula.metadata.get("formula_decision") == "lock"
    assert formula.metadata.get("chosen_latex") in {"x^2", "x^{2}"}


def test_identity_conflict_prefers_azure_point_label() -> None:
    block = _formula(
        Candidate(source=CandidateSource.AZURE, value="A(2;-3)", confidence=0.7),
        Candidate(source=CandidateSource.PIX2TEX, value="d(2;-3)", confidence=0.9),
    )
    decision = resolve_formula_block(
        block,
        nearest_text="Cho điểm",
        conf_high=0.85,
        conf_low=0.5,
        similar_th=0.85,
    )
    assert decision["formula_decision"] == "needs_llm"
    assert decision["chosen_source"] == "azure"
    assert decision["chosen_latex"] == "A(2;-3)"
    assert "identity_conflict" in decision["formula_reason"]


def test_invalid_pix_latex_prefers_azure() -> None:
    block = _formula(
        Candidate(source=CandidateSource.AZURE, value="x^2", confidence=0.9),
        Candidate(source=CandidateSource.PIX2TEX, value=r"\v", confidence=0.95),
    )
    decision = resolve_formula_block(
        block,
        nearest_text="",
        conf_high=0.85,
        conf_low=0.5,
        similar_th=0.85,
    )
    assert decision["formula_decision"] == "lock"
    assert decision["chosen_source"] == "azure"
    assert decision["chosen_latex"] == "x^2"


def test_ocr_garbage_pix_does_not_lock() -> None:
    junk = (
        r"\scriptstyle{\frac{\scriptstyle{\mathrm{semmmm}}}"
        r"{\scriptstyle{\mathrm{clan}}}}"
    )
    block = _formula(
        Candidate(source=CandidateSource.AZURE, value=r"SA\perp SB", confidence=0.4),
        Candidate(source=CandidateSource.PIX2TEX, value=junk, confidence=0.95),
    )
    decision = resolve_formula_block(
        block,
        nearest_text="Khẳng định nào sau đây là sai?",
        conf_high=0.85,
        conf_low=0.5,
        similar_th=0.85,
    )
    assert (
        decision["formula_decision"] != "lock" or decision["chosen_source"] != "pix2tex"
    )
    assert "semmmm" not in (decision.get("chosen_latex") or "")


def test_single_source_garbage_goes_to_review() -> None:
    junk = r"\scriptstyle{\mathrm{semmmm}}\scriptstyle{\mathrm{lisi}}"
    block = _formula(
        Candidate(source=CandidateSource.PIX2TEX, value=junk, confidence=0.99),
    )
    decision = resolve_formula_block(
        block,
        nearest_text="",
        conf_high=0.85,
        conf_low=0.5,
        similar_th=0.85,
    )
    assert decision["formula_decision"] == "review"
    assert decision["chosen_latex"] == ""
