"""Provider-agnostic LLM structure resolver for exam import questions."""

import hashlib
import json
import logging
import re
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.clients.base_llm import LLMClient
from app.clients.openai_client import TokenUsage, estimate_cost_usd
from app.core.exceptions import (
    ExternalServiceError,
    JobValidationError,
    PermanentJobError,
    RetryableJobError,
)
from app.schemas.exam_imports import (
    BlockType,
    CandidateSource,
    DocumentBlock,
    QuestionChoice,
    QuestionStatement,
    ReviewIssue,
    ReviewIssueType,
    StructuredQuestion,
)
from app.services.exam_import.formula_decision import looks_like_ocr_garbage
from app.services.exam_import.gpt_batch_checkpoint import GptBatchCheckpoint
from app.services.exam_import.latex_postprocess import (
    apply_latex_postprocess,
)
from app.services.exam_import.markdown_math import (
    first_markdown_image_filename,
    normalize_math_delimiters_outside_tables,
)
from app.services.exam_import.media_crop import CroppedMedia
from app.services.exam_import.question_merge import (
    UnfinishedQuestion,
    cau_numbers_in_blocks,
    cau_numbers_in_questions,
    merge_split_questions,
    pages_for_cau_numbers,
    sort_questions_by_source_order,
    split_stem_statements,
    unfinished_from_last_question,
)

logger = logging.getLogger(__name__)

_FORMULA_PLACEHOLDER_RE = re.compile(
    r"(:formula:|\[formula\])",
    re.IGNORECASE,
)
_FORBIDDEN_FORMULA_TEXT_RE = re.compile(
    r"(?i)(công thức không rõ|công thức bị thiếu|thiếu dữ liệu gốc|\(formula\)|\bcông thức không rõ\b)",
)
_QUESTION_MARKER_RE = re.compile(r"(?i)^(Câu|PHẦN)\s+")
_CHOICE_LINE_RE = re.compile(r"(?i)^[A-D][\.\)]\s*")


class _LlmStructuredModel(BaseModel):
    """OpenAI structured-output models must avoid UUID format and minLength."""

    model_config = ConfigDict(extra="forbid")


class ExtractedChoice(_LlmStructuredModel):
    """Choice extracted by the LLM; IDs stay strings until post-parse."""

    label: str = Field(description="Choice label such as A, B, C, or D.")
    content: str = Field(description="Choice text, including inline LaTeX.")
    source_block_ids: list[str] = Field(
        default_factory=list,
        description="Document block IDs that contributed to this choice.",
    )

    @field_validator("source_block_ids", mode="before")
    @classmethod
    def _stringify_block_ids(cls, value: Any) -> list[str]:
        if not value:
            return []
        return [str(item) for item in value]


class ExtractedStatement(_LlmStructuredModel):
    """One đúng/sai statement. Do not solve it."""

    id: str = Field(description="Statement label such as a, b, c, or d.")
    content: str = Field(description="Statement text, including inline LaTeX.")
    is_correct: bool | None = Field(
        default=None,
        description="Printed Đúng/Sai key only. Null unless the page prints the key.",
    )
    source_block_ids: list[str] = Field(
        default_factory=list,
        description="Document block IDs that contributed to this statement.",
    )

    @field_validator("source_block_ids", mode="before")
    @classmethod
    def _stringify_block_ids(cls, value: Any) -> list[str]:
        if not value:
            return []
        return [str(item) for item in value]


class ExtractedQuestionItem(_LlmStructuredModel):
    """Internal model for structured question extraction from LLM."""

    sequence: int | None = Field(
        default=None,
        description="The sequence/number of the question if present (e.g., 1 for 'Câu 1')",
    )
    stem: str = Field(
        description=(
            "Full question content in document reading order: interleave plain text, "
            "embedded $LaTeX$ formulas, and references to fig_/table_ images. "
            "Never omit, summarize, or reorder blocks."
        ),
    )
    choices: list[ExtractedChoice] = Field(
        default_factory=list,
        description="List of multiple-choice options (label like 'A', 'B' and content).",
    )
    answer: str | None = Field(
        default=None,
        description=(
            "Always null unless answer-key extraction is enabled. "
            "Do not solve the question. Compat: comma-joined multi answers when enabled."
        ),
    )
    answers: list[str] = Field(
        default_factory=list,
        description="MCQ correct option labels (one or many). Empty for essay.",
    )
    statements: list[ExtractedStatement] = Field(
        default_factory=list,
        description=(
            "Đúng/sai claims labeled a–h. Empty for mcq and essay. "
            "Do not copy these lines into the stem."
        ),
    )
    question_type: Literal["mcq", "essay", "true_false"] | None = Field(
        default=None,
        description=(
            "mcq when A/B/C/D choices exist; true_false for đúng/sai statements "
            "without an A–D layer; essay for tự luận / chứng minh."
        ),
    )
    image: str | None = Field(
        default=None,
        description=(
            "Crop or Mathpix figure filename (fig_*.png / table_*.png) when the "
            "stem refers to a figure or table; null otherwise."
        ),
    )
    source_block_ids: list[str] = Field(
        default_factory=list,
        description="Document block IDs that contributed to this question.",
    )
    score: float | None = Field(
        default=None,
        description=(
            "Points the document assigns to THIS question: '(2 điểm)' next to it, or a "
            "section rule such as 'mỗi câu 2 điểm' / 'Phần tự luận (6 điểm)' shared by "
            "its questions (a section total over several questions without per-question "
            "points is split equally). null when the document gives no points."
        ),
    )

    @field_validator("source_block_ids", mode="before")
    @classmethod
    def _stringify_block_ids(cls, value: Any) -> list[str]:
        if not value:
            return []
        return [str(item) for item in value]

    @field_validator("score", mode="before")
    @classmethod
    def _positive_score(cls, value: Any) -> float | None:
        try:
            number = float(str(value).replace(",", ".")) if value is not None else None
        except ValueError:
            return None
        return number if number and number > 0 else None

    @field_validator("choices", mode="before")
    @classmethod
    def _coerce_choices(cls, value: Any) -> Any:
        if not value:
            return []
        coerced: list[Any] = []
        for item in value:
            if isinstance(item, QuestionChoice):
                coerced.append(
                    {
                        "label": item.label,
                        "content": item.content,
                        "source_block_ids": [
                            str(block_id) for block_id in item.source_block_ids
                        ],
                    }
                )
            else:
                coerced.append(item)
        return coerced


class ExtractedQuestionsResponse(_LlmStructuredModel):
    """Envelope model for strict structured LLM output."""

    questions: list[ExtractedQuestionItem] = Field(
        default_factory=list,
        description="List of questions resolved from the input blocks.",
    )


class CutClassificationItem(_LlmStructuredModel):
    """GPT classification of one parser-cut question. Stem is not rewritten."""

    sequence: int | None = Field(
        default=None,
        description="Câu number from the parser draft.",
    )
    question_type: Literal["mcq", "essay", "true_false"] = Field(
        description=(
            "mcq if A-H options exist; true_false for đúng/sai a)–d) claims "
            "without A–D; essay for tính/chứng minh/biện luận."
        ),
    )
    choices: list[ExtractedChoice] = Field(
        default_factory=list,
        description="A-H options when they were inside the stem; empty to keep parser choices.",
    )


class CutClassificationResponse(_LlmStructuredModel):
    """Envelope for classifying already-cut questions."""

    questions: list[CutClassificationItem] = Field(default_factory=list)


_CLASSIFY_PROMPT = """You classify exam questions already cut by a parser.
Do not rewrite stems. Do not extract new questions. Do not invent answers.
question_type=mcq if A-H options exist or should be moved from the stem into choices.
question_type=true_false when a)–d) are claims to mark Đúng or Sai and there is no A–D layer.
question_type=essay for tự luận tasks (tính, chứng minh, biện luận, vẽ).
If A-D sit inside the stem as options, copy them into choices.
Keep each sequence as given. JSON only.
"""


SYSTEM_PROMPT = """You are an expert at converting Vietnamese/English Math exam pages into structured quizzes.

You receive document blocks and crop filenames (no images):
1) document_blocks: OCR/layout text, formulas, tables in reading order
2) images_metadata: fig_/table_ crop filenames — assign by context; formula_ crops are NOT question.image
3) locked_formulas: LaTeX already decided — MUST use as-is in $...$
4) needs_llm_formulas: conflicting / low-confidence formula CANDIDATES — first decide if each is actually math
5) not_formulas: Azure false positives (letter inside Vietnamese word). Write as PLAIN TEXT, never as $LaTeX$
6) uncertain_text: low-confidence OCR paragraphs — prefer clearer nearby text / locked LaTeX

Azure may replace a detected formula with :formula: in nearest_paragraph.
Example false positive: "Một trạm :formula: tế" + latex "y" → the word is "y tế", NOT a formula.

Your job: extract questions. For math:
- locked_formulas: copy latex EXACTLY into stem/choices. Do NOT rewrite.
- not_formulas: restore plain word (replace :formula: with plain_letter). Do NOT wrap in $.
- needs_llm_formulas: read nearest_text + azure + pix2tex.
  If letter/syllable inside Vietnamese prose, treat like not_formulas (plain text).
  If nearest_text looks like MCQ options (A. -1. B. 2.) and latex is A/B/C/D label, put label in choices; math is only the number/expression.
  Prefer suggested_latex when provided. Choose azure, pix2tex, OR corrected LaTeX — not confidence alone.
  When azure/pix disagree on point labels (A vs d) or N^* vs N^n, prefer plausible Azure uppercase/digit forms.
- Do NOT invent visual details from figures. You are not shown the PNG. Set image to the matching fig_/table_ filename from images_metadata when the stem refers to one.

Output schema (strict JSON fields):
- questions[].sequence: Câu number when visible
- questions[].stem: Markdown + $LaTeX$ in block order
- questions[].choices: [{label, content, source_block_ids}] for MCQ
- questions[].question_type: "mcq", "true_false", or "essay"
- questions[].statements: for true_false only, [{id, content}] with id a–h. Do not solve. is_correct null unless the page prints Đúng/Sai.
- questions[].answers: correct MCQ label(s); empty for essay and true_false
- questions[].answer: comma-joined answers or null for essay
- questions[].image: fig_*.png / table_*.png or null
- questions[].source_block_ids: every block used for that question
- questions[].score: points the document prints for the question ("(2 điểm)", "mỗi câu 2 điểm", "Phần II. Tự luận (6 điểm)"); a section total over several questions without per-question points is split equally; null when no points are printed. Never invent points.

Rules:
- Extract ONLY questions on THIS page/chunk.
- question_type="mcq" if A/B/C/D options exist; options ONLY in choices.
- LaTeX `\\begin{itemize}...\\item[A.]...\\end{itemize}` is a choice list — put those items in `choices`, never leave A–D in the stem. A later page that continues with `\\item[C.]` / `\\item[D.]` (no new `Câu N`) belongs to the open question.
- Preserve math delimiters `$...$` / `$$...$$` / `\\(...\\)` / `\\[...\\]`, LaTeX `tabular`, `<smiles>…</smiles>`, and `![](filename)` for figures. Never rewrite `$y=f(x)$` as `(y=f(x))`. Never convert LaTeX `tabular` or replace tables or images with `[table:]` or `[image:]` placeholders.
- question_type="true_false" for đúng/sai claims without A–D. Put each a)–h) line in statements, not in the stem and not in choices.
- question_type="essay" for tự luận / chứng minh / biện luận / vẽ. Essay sub-tasks stay in the stem. choices=[].
- PHẦN II (Đúng/Sai): ONE question per "Câu N". Stem is the situation. a)b)c)d) are statements — never split them into extra questions and never leave them only inside the stem.
- unfinished_from_previous_page: merge continuation into ONE question; no orphan a)b)c)d).
- If page ends mid-stem without a)b)c)d), emit partial essay so next page can merge.
- PHẦN III (trả lời ngắn): one object per "Câu N".
- tables[].following_text MUST appear in stem AFTER table reference.
- MCQ: if A/B/C use "$D=...$", choice D must use same leading symbol form.
- NEVER modify locked_formulas. NEVER turn not_formulas into math.
- Candidates are alternatives, not ranked answers. When one LaTeX value is required, prefer Mathpix, then Azure, then OMML, then Pix2Tex.
- Exponents: $2^{x+3}$ NOT $2^x+3$. Lowercase vectors: $\\overset{\\rightarrow}{u}$. Uppercase: $\\overrightarrow{AB}$.
- Do not solve questions or invent answer keys. Set `answer`/`answers` empty unless answer-key extraction is enabled.
- Output JSON only.
"""

_NO_SOLVE_PROMPT = (
    "Answer extraction is disabled. You must set every question's `answer` field to null. "
    "Do not solve, grade, or guess keys."
)
_ALLOW_KEY_PROMPT = (
    "Answer extraction is enabled. Copy an answer only when the document text "
    "contains an explicit answer key or answer table for that question. Never compute it."
)


def iter_page_batches(
    page_numbers: list[int],
    by_page: dict[int, list[DocumentBlock]],
    crops_by_page: dict[int, list[CroppedMedia]],
    *,
    max_blocks: int,
) -> list[tuple[list[DocumentBlock], list[CroppedMedia]]]:
    """Group consecutive pages until the block cap is hit.

    An oversized page is emitted alone so the caller can window it.
    Crop lists travel with the batch for filename metadata only — GPT does not
    receive PNG bytes.
    """
    batches: list[tuple[list[DocumentBlock], list[CroppedMedia]]] = []
    current_blocks: list[DocumentBlock] = []
    current_crops: list[CroppedMedia] = []

    def flush() -> None:
        nonlocal current_blocks, current_crops
        if current_blocks:
            batches.append((current_blocks, current_crops))
            current_blocks = []
            current_crops = []

    for page_no in page_numbers:
        page_blocks = list(by_page[page_no])
        page_crops = list(crops_by_page.get(page_no, []))
        if not current_blocks:
            current_blocks = page_blocks
            current_crops = page_crops
            if len(current_blocks) > max_blocks:
                flush()
            continue
        if len(current_blocks) + len(page_blocks) <= max_blocks:
            current_blocks.extend(page_blocks)
            current_crops.extend(page_crops)
            continue
        flush()
        current_blocks = page_blocks
        current_crops = page_crops
        if len(current_blocks) > max_blocks:
            flush()

    flush()
    return batches


_GPT_STRUCTURE_ISSUE_TYPES = frozenset(
    {
        ReviewIssueType.PAGE_BREAK_ANOMALY,
        ReviewIssueType.QUESTION_SEQUENCE_WARNING,
    }
)


def _structure_issues_for_gpt(issues: list[ReviewIssue]) -> list[ReviewIssue]:
    """Keep only issues that affect question boundaries, not OCR/formula quality."""
    return [issue for issue in issues if issue.issue_type in _GPT_STRUCTURE_ISSUE_TYPES]


def _issue_type_counts(issues: list[ReviewIssue]) -> str:
    counts: dict[str, int] = {}
    for issue in issues:
        key = issue.issue_type.value
        counts[key] = counts.get(key, 0) + 1
    if not counts:
        return "-"
    return ",".join(f"{name}:{count}" for name, count in sorted(counts.items()))


def _batch_fingerprint(
    *,
    model: str | None,
    blocks: list[DocumentBlock],
    unfinished: UnfinishedQuestion | None,
) -> str:
    digest = hashlib.sha256()
    digest.update((model or "").encode("utf-8"))
    digest.update(b"\0")
    if unfinished is not None:
        digest.update(unfinished.kind.encode("utf-8"))
        digest.update(b"\0")
        digest.update((unfinished.stem or "").encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(unfinished.sequence or "").encode("utf-8"))
    digest.update(b"\0")
    for block in blocks:
        digest.update(str(block.block_id).encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(block.page_number).encode("utf-8"))
        digest.update(b"\0")
        digest.update(block.block_type.value.encode("utf-8"))
        digest.update(b"\0")
        digest.update((block.text or "").encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()[:32]


class LLMStructureResolver:
    """Resolves exam document blocks into structured questions using an LLMClient.

    Packs consecutive pages into one GPT request until ``max_blocks_per_batch``.
    Crop filenames go in the JSON payload; PNG bytes are never sent. Unfinished
    stems carry across batches. A single oversized page is windowed; default
    overlap is 0 because unfinished carry already covers a split question.
    Successful batches are checkpointed so a job retry skips GPT calls that
    already completed.

    Implements the ``StructureResolver`` protocol from ``app.services.exam_import_stages``.

    Args:
        client: Configured ``LLMClient`` instance.
        model_name: Optional override for the LLM model name.
        max_blocks_per_batch: Maximum blocks per batch sent to LLM.
        batch_overlap: Overlapping blocks between adjacent windows of one page.
        allow_answer_extraction: When False, strip ``answer`` after parse.
        checkpoint: Optional store for completed GPT batches.
    """

    def __init__(
        self,
        client: LLMClient,
        model_name: str | None = None,
        max_blocks_per_batch: int = 24,
        batch_overlap: int = 0,
        allow_answer_extraction: bool = False,
        checkpoint: GptBatchCheckpoint | None = None,
    ) -> None:
        self._client = client
        self._model_name = model_name
        self._max_blocks_per_batch = max_blocks_per_batch
        self._batch_overlap = max(0, batch_overlap)
        self._allow_answer_extraction = allow_answer_extraction
        self._checkpoint = checkpoint
        self._job_id: UUID | None = None
        self._gpt_request_count = 0
        self._usage_total = TokenUsage()

    async def resolve(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
        media_crops: list[CroppedMedia] | None = None,
        job_id: UUID | None = None,
    ) -> list[StructuredQuestion]:
        """Resolve document blocks and pre-validation issues into structured questions."""
        if not blocks:
            logger.info(
                "No document blocks provided to structure resolver; returning empty list"
            )
            return []

        crops = media_crops or []
        self._job_id = job_id
        self._reset_usage_totals()
        try:
            questions = await self._resolve_by_pages(blocks, issues, crops)
            questions = merge_split_questions(questions)
            questions = self._post_process_questions(questions, blocks)
            questions = enrich_table_stems(questions, blocks, crops)
            return sort_questions_by_source_order(questions, blocks)
        finally:
            self._log_usage_totals()

    async def classify_cut_questions(
        self,
        questions: list[StructuredQuestion],
        *,
        job_id: UUID | None = None,
    ) -> list[StructuredQuestion]:
        """Classify parser-cut questions without re-extracting OCR blocks."""
        if not questions:
            return []
        self._job_id = job_id
        self._reset_usage_totals()
        payload = {
            "questions": [
                {
                    "sequence": question.sequence,
                    "stem": question.stem,
                    "choices": [
                        {"label": choice.label, "content": choice.content}
                        for choice in question.choices
                    ],
                    "reasons": (question.metadata or {}).get("ambiguous_reasons") or [],
                    "section": ((question.metadata or {}).get("section") or {}),
                }
                for question in questions
            ]
        }
        messages = [
            {"role": "system", "content": _CLASSIFY_PROMPT},
            {
                "role": "user",
                "content": (
                    "Classify these already-cut questions. Keep stems. "
                    f"{json.dumps(payload, ensure_ascii=False)}"
                ),
            },
        ]
        logger.info(
            "Classifying cut questions with GPT count=%s model=%s",
            len(questions),
            self._model_name or "default",
        )
        try:
            response = await self._client.create_structured_completion(
                messages=messages,
                response_model=CutClassificationResponse,
                model=self._model_name,
                temperature=0.0,
            )
            self._record_chunk_usage()
        except (PermanentJobError, RetryableJobError, JobValidationError):
            raise
        except ExternalServiceError as exc:
            raise RetryableJobError(f"LLM external service failure: {exc}") from exc
        finally:
            self._log_usage_totals()
        return _apply_cut_classifications(questions, response.questions)

    def _reset_usage_totals(self) -> None:
        self._gpt_request_count = 0
        self._usage_total = TokenUsage()

    def _record_chunk_usage(self) -> None:
        self._gpt_request_count += 1
        usage = getattr(self._client, "last_usage", None)
        if isinstance(usage, TokenUsage):
            self._usage_total = self._usage_total + usage

    def _log_usage_totals(self) -> None:
        if self._gpt_request_count == 0:
            return
        cost = estimate_cost_usd(self._model_name, self._usage_total)
        cost_text = f"{cost:.6f}" if cost is not None else "unknown"
        logger.info(
            "GPT structure resolve TOTAL requests=%s input_tokens=%s output_tokens=%s "
            "cached_tokens=%s reasoning_tokens=%s total_tokens=%s estimated_cost_usd=%s "
            "model=%s",
            self._gpt_request_count,
            self._usage_total.input_tokens,
            self._usage_total.output_tokens,
            self._usage_total.cached_tokens,
            self._usage_total.reasoning_tokens,
            self._usage_total.total_tokens,
            cost_text,
            self._model_name or "default",
        )

    async def _resolve_by_pages(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
        media_crops: list[CroppedMedia],
    ) -> list[StructuredQuestion]:
        """Pack consecutive pages into GPT batches; window only oversized pages."""
        by_page: dict[int, list[DocumentBlock]] = defaultdict(list)
        for block in blocks:
            by_page[block.page_number].append(block)

        crops_by_page: dict[int, list[CroppedMedia]] = defaultdict(list)
        for crop in media_crops:
            crops_by_page[crop.page_number].append(crop)

        page_numbers = sorted(by_page.keys())
        logger.info(
            "Resolving structure by page batches page_count=%s block_count=%s "
            "crop_count=%s max_blocks_per_batch=%s overlap=%s",
            len(page_numbers),
            len(blocks),
            len(media_crops),
            self._max_blocks_per_batch,
            self._batch_overlap,
        )

        all_questions: list[StructuredQuestion] = []
        unfinished: UnfinishedQuestion | None = None

        for batch_blocks, batch_crops in iter_page_batches(
            page_numbers,
            by_page,
            crops_by_page,
            max_blocks=self._max_blocks_per_batch,
        ):
            batch_ids = {block.block_id for block in batch_blocks}
            batch_issues = [issue for issue in issues if issue.block_id in batch_ids]
            pages_in_batch = sorted({block.page_number for block in batch_blocks})
            single_page_doc = len(page_numbers) == 1
            page_has_cau_markers = any(
                _QUESTION_MARKER_RE.search(block.text or "")
                for block in batch_blocks
                if block.block_type == BlockType.TEXT
            )
            logger.info(
                "GPT structure batch pages=%s block_count=%s crop_count=%s",
                pages_in_batch,
                len(batch_blocks),
                len(batch_crops),
            )
            if len(batch_blocks) <= self._max_blocks_per_batch or (
                single_page_doc and page_has_cau_markers
            ):
                page_questions = await self._resolve_chunk(
                    batch_blocks,
                    batch_issues,
                    batch_crops,
                    unfinished_from_previous=unfinished,
                )
            else:
                logger.info(
                    "Windowing oversized page batch pages=%s blocks=%s batch=%s overlap=%s",
                    pages_in_batch,
                    len(batch_blocks),
                    self._max_blocks_per_batch,
                    self._batch_overlap,
                )
                page_questions = await self._resolve_windowed(
                    batch_blocks,
                    batch_issues,
                    batch_crops,
                    unfinished_from_previous=unfinished,
                )

            all_questions.extend(page_questions)
            unfinished = unfinished_from_last_question(page_questions)

        return all_questions

    async def _recover_underextracted_pages(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
        media_crops: list[CroppedMedia],
        questions: list[StructuredQuestion],
    ) -> list[StructuredQuestion]:
        """Second GPT pass on tail pages when TEXT markers outnumber resolved questions."""
        expected = cau_numbers_in_blocks(blocks)
        found = cau_numbers_in_questions(questions)
        missing = expected - found if expected else set()
        tail_blocks = self._tail_blocks_after_last_question_page(blocks, questions)

        if expected and len(questions) >= len(expected) and not tail_blocks:
            return questions
        if not missing and not tail_blocks:
            return questions

        recovery_blocks: list[DocumentBlock] = []
        if missing:
            recovery_pages = pages_for_cau_numbers(blocks, missing)
            if recovery_pages:
                min_page = min(recovery_pages)
                recovery_blocks = [
                    block for block in blocks if block.page_number >= min_page
                ]
        if not recovery_blocks:
            recovery_blocks = tail_blocks
        if not recovery_blocks:
            return questions

        block_ids = {block.block_id for block in recovery_blocks}
        recovery_issues = [issue for issue in issues if issue.block_id in block_ids]
        recovery_crops = [crop for crop in media_crops if crop.block_id in block_ids]
        logger.info(
            "Structure recovery pass missing_cau=%s blocks=%s",
            sorted(missing) if missing else "tail-pages",
            len(recovery_blocks),
        )

        missing_hint = (
            ", ".join(str(number) for number in sorted(missing))
            if missing
            else "remaining tail pages"
        )
        recovered = await self._resolve_chunk(
            recovery_blocks,
            recovery_issues,
            recovery_crops,
            unfinished_from_previous=unfinished_from_last_question(questions),
            user_prefix_override=(
                "RECOVERY PASS: prior per-page extraction missed Câu "
                f"{missing_hint}. "
                "Extract EVERY question from these blocks. "
                "Do not re-emit questions already complete unless merging missing choices.\n\n"
            ),
        )
        if not recovered:
            return questions

        combined = [*questions, *recovered]
        return self._dedupe_by_sequence(combined)

    @staticmethod
    def _tail_blocks_after_last_question_page(
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[DocumentBlock]:
        """Blocks on pages after the last page referenced by any resolved question."""
        if not blocks or not questions:
            return []
        blocks_by_id = {block.block_id: block for block in blocks}
        question_pages: set[int] = set()
        for question in questions:
            for block_id in question.source_block_ids:
                block = blocks_by_id.get(block_id)
                if block is not None:
                    question_pages.add(block.page_number)
        if not question_pages:
            return []
        max_question_page = max(question_pages)
        max_document_page = max(block.page_number for block in blocks)
        if max_question_page >= max_document_page:
            return []
        return [block for block in blocks if block.page_number >= max_question_page]

    async def _resolve_chunk(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
        media_crops: list[CroppedMedia],
        *,
        unfinished_from_previous: UnfinishedQuestion | None = None,
        user_prefix_override: str | None = None,
    ) -> list[StructuredQuestion]:
        """Resolve a single batch of document blocks."""
        structure_issues = _structure_issues_for_gpt(issues)
        fingerprint = _batch_fingerprint(
            model=self._model_name,
            blocks=blocks,
            unfinished=unfinished_from_previous,
        )
        cached = await self._load_checkpoint(fingerprint)
        if cached is not None:
            logger.info(
                "GPT structure batch cache hit fingerprint=%s block_count=%s "
                "questions=%s",
                fingerprint,
                len(blocks),
                len(cached),
            )
            return cached

        prompt_payload = self._build_prompt_payload(
            blocks,
            structure_issues,
            media_crops,
            unfinished_from_previous=unfinished_from_previous,
        )
        policy = (
            _ALLOW_KEY_PROMPT if self._allow_answer_extraction else _NO_SOLVE_PROMPT
        )

        user_prefix = user_prefix_override or (
            "Convert this page/chunk into the quiz JSON schema. "
            "Only questions on this page/chunk. "
            "Use document_blocks for reading order and block_ids. "
            "Use locked_formulas verbatim. Skip not_formulas (plain text). "
            "For needs_llm_formulas, check context before treating as math. "
            "Include tables[].following_text in stems. "
            "Keep A–D choice symbol prefixes consistent (e.g. D=).\n\n"
        )
        if user_prefix_override is None:
            expected = cau_numbers_in_blocks(blocks)
            if expected:
                user_prefix = (
                    f"Extract ALL Câu {min(expected)}–{max(expected)} visible on this page/chunk. "
                ) + user_prefix
        if user_prefix_override is None and unfinished_from_previous is not None:
            if unfinished_from_previous.kind == "mcq":
                user_prefix = (
                    "IMPORTANT: unfinished_from_previous_page is an MCQ that ended "
                    "mid-page (stem and some A–D options on the prior page). "
                    "Complete that SAME question using blocks on this page — append "
                    "missing choices; do NOT start a duplicate Câu N.\n\n"
                ) + user_prefix
            else:
                user_prefix = (
                    "IMPORTANT: unfinished_from_previous_page contains a stem from the prior "
                    "page that ended mid-question. Merge continuation into one question with "
                    "that stem; do not emit orphan items starting with only a).\n\n"
                ) + user_prefix

        text_payload = f"{policy}\n\n{user_prefix}{prompt_payload}"
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": text_payload,
            },
        ]

        logger.info(
            "Resolving chunk with LLMClient block_count=%d gpt_issues=%d "
            "skipped_issues=%d issue_types=%s model=%s has_unfinished=%s "
            "crop_count=%s fingerprint=%s",
            len(blocks),
            len(structure_issues),
            len(issues) - len(structure_issues),
            _issue_type_counts(issues),
            self._model_name or "default",
            bool(unfinished_from_previous),
            len(media_crops),
            fingerprint,
        )

        try:
            response: ExtractedQuestionsResponse = (
                await self._client.create_structured_completion(
                    messages=messages,
                    response_model=ExtractedQuestionsResponse,
                    model=self._model_name,
                    temperature=0.0,
                )
            )
            self._record_chunk_usage()
        except (PermanentJobError, RetryableJobError, JobValidationError):
            raise
        except ExternalServiceError as exc:
            logger.warning(
                "External service error during structure resolution: %s", exc
            )
            raise RetryableJobError(f"LLM external service failure: {exc}") from exc
        except (TypeError, KeyError, AttributeError, ValueError) as exc:
            logger.exception(
                "Programming or mapping error during structure resolution: %s", exc
            )
            raise PermanentJobError(
                f"Fatal processing error in structure resolver: {exc}"
            ) from exc

        valid_images = {
            crop.filename for crop in media_crops if crop.kind in {"figure", "table"}
        }
        questions: list[StructuredQuestion] = []
        for q in response.questions:
            image = q.image
            if image in ("", "null", "None"):
                image = None
            if image and image not in valid_images:
                image = None
            stem = (
                normalize_math_delimiters_outside_tables((q.stem or "").strip())
                or "(empty stem)"
            )
            if not image:
                image = first_markdown_image_filename(stem)
            answers = _normalize_answers(
                q.answers, q.answer, q.question_type, q.choices
            )
            if not self._allow_answer_extraction:
                answers = []
            question_type = q.question_type
            if question_type is None:
                if q.statements:
                    question_type = "true_false"
                else:
                    question_type = "mcq" if q.choices or answers else "essay"
            if question_type in {"essay", "true_false"}:
                answers = []
            answer = ",".join(answers) if answers else None
            statements = _to_question_statements(q.statements)
            if question_type == "true_false" and not statements:
                lifted_stem, lifted = split_stem_statements(stem)
                if lifted:
                    stem = lifted_stem or stem
                    statements = lifted
            if question_type == "true_false":
                choices: list[QuestionChoice] = []
            else:
                choices = _to_question_choices(q.choices)
            if not self._allow_answer_extraction:
                statements = [
                    item.model_copy(update={"is_correct": None}) for item in statements
                ]
            questions.append(
                StructuredQuestion(
                    sequence=q.sequence if q.sequence and q.sequence >= 1 else None,
                    stem=stem,
                    choices=choices,
                    statements=statements,
                    answer=answer,
                    answers=answers,
                    question_type=question_type,
                    image=image,
                    source_block_ids=_to_uuids(q.source_block_ids),
                    score=q.score,
                )
            )
        await self._save_checkpoint(fingerprint, questions)
        return questions

    async def _load_checkpoint(
        self, fingerprint: str
    ) -> list[StructuredQuestion] | None:
        if self._checkpoint is None or self._job_id is None:
            return None
        try:
            return await self._checkpoint.load(self._job_id, fingerprint)
        except Exception:
            logger.warning(
                "GPT batch checkpoint load failed fingerprint=%s",
                fingerprint,
                exc_info=True,
            )
            return None

    async def _save_checkpoint(
        self,
        fingerprint: str,
        questions: list[StructuredQuestion],
    ) -> None:
        if self._checkpoint is None or self._job_id is None:
            return
        try:
            await self._checkpoint.save(self._job_id, fingerprint, questions)
        except Exception:
            logger.warning(
                "GPT batch checkpoint save failed fingerprint=%s",
                fingerprint,
                exc_info=True,
            )

    async def _resolve_windowed(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
        media_crops: list[CroppedMedia],
        *,
        unfinished_from_previous: UnfinishedQuestion | None = None,
    ) -> list[StructuredQuestion]:
        """Partition an oversized page into windows; overlap is optional."""
        all_questions: list[StructuredQuestion] = []
        unfinished = unfinished_from_previous

        step = max(1, self._max_blocks_per_batch - self._batch_overlap)
        block_count = len(blocks)

        for start_idx in range(0, block_count, step):
            end_idx = min(block_count, start_idx + self._max_blocks_per_batch)
            chunk_blocks = blocks[start_idx:end_idx]
            chunk_block_ids = {b.block_id for b in chunk_blocks}
            chunk_issues = [i for i in issues if i.block_id in chunk_block_ids]
            chunk_crops = [
                crop for crop in media_crops if crop.block_id in chunk_block_ids
            ]

            chunk_questions = await self._resolve_chunk(
                chunk_blocks,
                chunk_issues,
                chunk_crops,
                unfinished_from_previous=unfinished,
            )

            for q in chunk_questions:
                if not self._is_duplicate_question(q, all_questions):
                    all_questions.append(q)

            unfinished = unfinished_from_last_question(chunk_questions)

            if end_idx >= block_count:
                break

        return all_questions

    @classmethod
    def _post_process_questions(
        cls,
        questions: list[StructuredQuestion],
        blocks: list[DocumentBlock],
    ) -> list[StructuredQuestion]:
        """Drop hallucinations, dedupe near-duplicate sequences, fill formula placeholders."""
        known_ids = {b.block_id for b in blocks}
        blocks_by_id = {b.block_id: b for b in blocks}

        grounded: list[StructuredQuestion] = []
        for question in questions:
            valid_sources = [
                bid for bid in question.source_block_ids if bid in known_ids
            ]
            if not valid_sources:
                logger.info(
                    "Dropping question without grounded source_block_ids sequence=%s",
                    question.sequence,
                )
                continue
            filled = cls._replace_formula_placeholders(
                question.model_copy(update={"source_block_ids": valid_sources}),
                blocks_by_id,
            )
            grounded.append(filled)

        deduped = cls._dedupe_by_sequence(grounded)
        filtered = cls._filter_by_text_markers(deduped, blocks, blocks_by_id)
        return apply_latex_postprocess(filtered, blocks)

    @classmethod
    def _filter_by_text_markers(
        cls,
        questions: list[StructuredQuestion],
        blocks: list[DocumentBlock],
        blocks_by_id: dict[UUID, DocumentBlock],
    ) -> list[StructuredQuestion]:
        """Drop formula-only invented questions when text-grounded ones exist.

        Marker membership is not used to hard-drop (OCR may miss ``Câu N`` on
        OLE-heavy DOCX); ``QuestionMarkerCountRule`` still warns in post-validate.
        """
        del blocks  # markers intentionally not used for hard filtering
        with_text = [q for q in questions if cls._has_text_source(q, blocks_by_id)]
        if with_text and len(with_text) < len(questions):
            logger.info(
                "Filtered formula-only invented questions kept=%s dropped=%s",
                len(with_text),
                len(questions) - len(with_text),
            )
            return with_text
        return questions

    @staticmethod
    def _has_text_source(
        question: StructuredQuestion,
        blocks_by_id: dict[UUID, DocumentBlock],
    ) -> bool:
        for block_id in question.source_block_ids:
            block = blocks_by_id.get(block_id)
            if block is not None and block.block_type == BlockType.TEXT:
                return True
        return False

    @classmethod
    def _replace_formula_placeholders(
        cls,
        question: StructuredQuestion,
        blocks_by_id: dict[UUID, DocumentBlock],
    ) -> StructuredQuestion:
        hints = cls._formula_hints_for_question(question, blocks_by_id)
        hint_iter = iter(hints)

        def _next_hint(_match: re.Match[str]) -> str:
            try:
                return next(hint_iter)
            except StopIteration:
                return _match.group(0)

        def _fill(text: str) -> str:
            if not hints or not _FORMULA_PLACEHOLDER_RE.search(text):
                return text
            return _FORMULA_PLACEHOLDER_RE.sub(_next_hint, text)

        # Stem first, then choices — matches typical reading / placeholder order.
        filled_stem = _fill(question.stem)
        new_choices = [
            choice.model_copy(update={"content": _fill(choice.content)})
            for choice in question.choices
        ]
        return question.model_copy(update={"stem": filled_stem, "choices": new_choices})

    @classmethod
    def _scrub_forbidden_formula_text(
        cls,
        question: StructuredQuestion,
        blocks_by_id: dict[UUID, DocumentBlock],
    ) -> StructuredQuestion:
        """Replace GPT 'formula unclear' placeholders with block LaTeX hints when available."""
        hints = cls._formula_hints_for_question(question, blocks_by_id)
        if not hints:
            return question
        hint_iter = iter(hints)

        def _swap(text: str) -> str:
            if not text or not _FORBIDDEN_FORMULA_TEXT_RE.search(text):
                return text
            stripped = text.strip()
            inner = re.sub(r"^\(+|\)+$", "", stripped).strip()
            if _FORBIDDEN_FORMULA_TEXT_RE.search(inner) and len(inner) <= 120:
                try:
                    return next(hint_iter)
                except StopIteration:
                    return text
            try:
                replacement = next(hint_iter)
            except StopIteration:
                return text
            return _FORBIDDEN_FORMULA_TEXT_RE.sub(replacement, text, count=1)

        return question.model_copy(
            update={
                "stem": _swap(question.stem),
                "choices": [
                    choice.model_copy(update={"content": _swap(choice.content or "")})
                    for choice in question.choices
                ],
            }
        )

    @classmethod
    def _formula_hints_for_question(
        cls,
        question: StructuredQuestion,
        blocks_by_id: dict[UUID, DocumentBlock],
    ) -> list[str]:
        """Ordered replacement strings for successive :formula: placeholders."""
        hints: list[str] = []
        for block_id in question.source_block_ids:
            block = blocks_by_id.get(block_id)
            if block is None:
                continue
            formatted = cls._hint_from_block(block)
            if formatted:
                hints.append(formatted)
        if hints:
            return hints
        # Fallback: any preferred candidate on sourced blocks (legacy single-hint path)
        for block_id in question.source_block_ids:
            block = blocks_by_id.get(block_id)
            if block is None:
                continue
            raw = _preferred_formula_hint(block)
            if raw and not _FORMULA_PLACEHOLDER_RE.fullmatch(raw.strip()):
                hints.append(_format_math_hint(raw, plain=False))
        return hints

    @classmethod
    def _hint_from_block(cls, block: DocumentBlock) -> str | None:
        meta = block.metadata or {}
        decision = meta.get("formula_decision")
        chosen = (meta.get("chosen_latex") or "").strip()
        if decision == "not_formula" and chosen:
            return chosen
        if (
            decision == "lock"
            and chosen
            and not _FORMULA_PLACEHOLDER_RE.fullmatch(chosen)
        ):
            if looks_like_ocr_garbage(chosen):
                return None
            return _format_math_hint(chosen, plain=False)
        if block.block_type != BlockType.FORMULA and not block.candidates:
            return None
        if decision in {"needs_llm", "review", None}:
            raw = chosen or _preferred_formula_hint(block)
            if raw and looks_like_ocr_garbage(raw):
                raw = _preferred_formula_hint(block, prefer_azure=True)
            if raw and not _FORMULA_PLACEHOLDER_RE.fullmatch(raw.strip()):
                if looks_like_ocr_garbage(raw):
                    return None
                return _format_math_hint(raw, plain=False)
        return None

    @classmethod
    def _dedupe_by_sequence(
        cls,
        questions: list[StructuredQuestion],
    ) -> list[StructuredQuestion]:
        """Collapse near-duplicate questions that share sequence and content/sources."""
        kept: list[StructuredQuestion] = []
        for question in questions:
            replaced = False
            for index, existing in enumerate(kept):
                if not cls._should_collapse_sequence_pair(question, existing):
                    continue
                kept[index] = cls._prefer_question(existing, question)
                replaced = True
                break
            if not replaced:
                kept.append(question)
        return kept

    @classmethod
    def _should_collapse_sequence_pair(
        cls,
        left: StructuredQuestion,
        right: StructuredQuestion,
    ) -> bool:
        if left.sequence is None or right.sequence is None:
            return False
        if left.sequence != right.sequence:
            return False
        left_sources = set(left.source_block_ids)
        right_sources = set(right.source_block_ids)
        if left_sources and right_sources:
            shared = left_sources & right_sources
            overlap = len(shared) / min(len(left_sources), len(right_sources))
            if overlap >= 0.5:
                # Same sequence + shared sources: collapse near-duplicate over-splits.
                return cls._stems_near_duplicate(left.stem, right.stem)
        # Distinct source sets (e.g. Phần I / Phần II both "Câu 1"): keep both
        # unless stems are exactly the same after normalize.
        return cls._normalize_stem(left.stem) == cls._normalize_stem(right.stem)

    @classmethod
    def _stems_near_duplicate(cls, left: str, right: str) -> bool:
        left_n = cls._normalize_stem(left)
        right_n = cls._normalize_stem(right)
        if not left_n or not right_n:
            return False
        if left_n == right_n:
            return True
        return SequenceMatcher(None, left_n, right_n).ratio() >= 0.95

    @staticmethod
    def _prefer_question(
        first: StructuredQuestion,
        second: StructuredQuestion,
    ) -> StructuredQuestion:
        first_score = (len(first.source_block_ids), len(first.stem), len(first.choices))
        second_score = (
            len(second.source_block_ids),
            len(second.stem),
            len(second.choices),
        )
        return second if second_score > first_score else first

    @staticmethod
    def _is_duplicate_question(
        candidate: StructuredQuestion,
        existing_questions: list[StructuredQuestion],
    ) -> bool:
        """Return true only for likely sliding-window duplicates."""
        candidate_stem = LLMStructureResolver._normalize_stem(candidate.stem)
        candidate_sources = set(candidate.source_block_ids)

        for existing in existing_questions:
            existing_sources = set(existing.source_block_ids)
            existing_stem = LLMStructureResolver._normalize_stem(existing.stem)

            if not candidate_sources or not existing_sources:
                continue

            shared_sources = candidate_sources & existing_sources
            if not shared_sources:
                continue

            source_overlap = len(shared_sources) / min(
                len(candidate_sources),
                len(existing_sources),
            )
            stems_match = candidate_stem and (
                candidate_stem == existing_stem
                or SequenceMatcher(None, candidate_stem, existing_stem).ratio() >= 0.86
            )

            if source_overlap >= 0.5 and stems_match:
                return True

        return False

    @staticmethod
    def _normalize_stem(stem: str) -> str:
        """Normalize stem text enough to identify repeated overlap output."""
        return " ".join(stem.casefold().split())

    def _build_prompt_payload(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
        media_crops: list[CroppedMedia],
        *,
        unfinished_from_previous: UnfinishedQuestion | None = None,
    ) -> str:
        compact_blocks: list[dict[str, Any]] = []
        locked_formulas: list[dict[str, Any]] = []
        needs_llm_formulas: list[dict[str, Any]] = []
        not_formulas: list[dict[str, Any]] = []

        for b in blocks:
            compact: dict[str, Any] = {
                "block_id": str(b.block_id),
                "page": b.page_number,
                "type": b.block_type.value,
                "layout_text": b.text,
                "crop_filename": (b.metadata or {}).get("crop_filename"),
            }
            if b.block_type == BlockType.FORMULA:
                compact["preferred_hint"] = _preferred_formula_hint(b)
                compact["formula_decision"] = (b.metadata or {}).get("formula_decision")
            compact_blocks.append(compact)
            if b.block_type != BlockType.FORMULA:
                continue
            meta = b.metadata or {}
            decision = meta.get("formula_decision")
            nearest = meta.get("nearest_text") or ""
            if decision == "lock":
                locked_formulas.append(
                    {
                        "block_id": str(b.block_id),
                        "latex": meta.get("chosen_latex") or "",
                        "source": meta.get("chosen_source") or "none",
                    }
                )
            elif decision == "not_formula":
                not_formulas.append(
                    {
                        "block_id": str(b.block_id),
                        "plain_letter": meta.get("chosen_latex") or "",
                        "nearest_text": nearest,
                    }
                )
            elif decision in {"needs_llm", "review", None}:
                by_source: dict[str, str] = {}
                for candidate in b.candidates:
                    source = candidate.source
                    key = source.value if hasattr(source, "value") else str(source)
                    by_source.setdefault(key, candidate.value)
                needs_llm_formulas.append(
                    {
                        "block_id": str(b.block_id),
                        "azure": by_source.get("azure"),
                        "pix2tex": by_source.get("pix2tex"),
                        "omml": by_source.get("omml"),
                        "nearest_text": nearest,
                        "decision": decision or "needs_llm",
                        "semantic_hint": meta.get("semantic_hint"),
                        "suggested_latex": meta.get("suggested_latex"),
                        "suspect_not_formula": meta.get(
                            "formula_reason", ""
                        ).startswith("false_positive")
                        or "suspect" in str(meta.get("formula_reason", "")),
                    }
                )

        compact_issues: list[dict[str, Any]] = [
            {
                "block_id": str(i.block_id) if i.block_id else None,
                "page": i.page_number,
                "type": i.issue_type.value,
                "severity": i.severity.value,
                "message": i.message,
            }
            for i in issues
        ]

        images_metadata = [
            {
                "filename": crop.filename,
                "kind": crop.kind,
                "page": crop.page_number,
                "block_id": str(crop.block_id),
            }
            for crop in media_crops
            if crop.kind in {"figure", "table"}
        ]

        table_crops = sorted(
            [crop for crop in media_crops if crop.kind == "table"],
            key=lambda crop: (crop.page_number, crop.y0),
        )
        table_blocks = [
            block
            for block in blocks
            if block.block_type == BlockType.TABLE and block.bbox is not None
        ]
        table_blocks.sort(
            key=lambda block: (
                block.page_number,
                block.bbox.y if block.bbox else 0.0,
            )
        )
        tables: list[dict[str, Any]] = []
        for index, table_block in enumerate(table_blocks):
            y0 = table_block.bbox.y if table_block.bbox else 0.0
            suggested = (
                table_crops[index].filename if index < len(table_crops) else None
            )
            if suggested is None:
                suggested = (table_block.metadata or {}).get("crop_filename")
            tables.append(
                {
                    "block_id": str(table_block.block_id),
                    "page": table_block.page_number,
                    "y0": y0,
                    "content": table_block.text,
                    "suggested_image": suggested,
                    "following_text": _text_after_table(
                        blocks,
                        y0,
                        table_block.page_number,
                    ),
                }
            )

        payload: dict[str, Any] = {
            "document_blocks": compact_blocks,
            "locked_formulas": locked_formulas,
            "needs_llm_formulas": needs_llm_formulas,
            "not_formulas": not_formulas,
            "images_metadata": images_metadata,
            "tables": tables,
            "pre_validation_issues": compact_issues,
            "instructions": [
                "document_blocks: reading-order OCR; use layout_text and block_ids.",
                "locked_formulas: MUST embed latex exactly — do not rewrite.",
                "not_formulas: write as plain Vietnamese text, never $math$.",
                "needs_llm_formulas: FIRST decide is_formula from nearest_text; if not math, use plain text.",
                "If suspect_choice_label: A/B/C/D next to a number is an MCQ label — do not put A inside $...$.",
                "If semantic_ambiguity: canonicalize bar/overline vs overrightarrow from context; suggested_latex is preferred.",
                "PHẦN II Đúng/Sai: one question per Câu, include a)b)c)d) in the same content — never split.",
                "If unfinished_from_previous_page is set, merge continuation into one question with that stem.",
                "tables[].following_text MUST be included in the stem when present (text under the table).",
                "Keep MCQ leading equals consistent (D= / V= / u_n=) across A–D.",
                "images_metadata: reference fig_/table_ filenames in question.image when relevant.",
                "Use 2^{x+3} not 2^x+3 when writing new LaTeX.",
                "Lowercase vectors: \\overset{\\rightarrow}{u} (not \\vec{u}).",
                "Uppercase segment vectors: \\overrightarrow{AB}.",
            ],
        }
        if unfinished_from_previous is not None:
            if unfinished_from_previous.kind == "mcq":
                labels = {
                    (choice.label or "").strip().upper()[:1]
                    for choice in unfinished_from_previous.choices
                }
                missing = sorted({"A", "B", "C", "D"} - labels)
                payload["unfinished_from_previous_page"] = {
                    "type": "mcq",
                    "stem": unfinished_from_previous.stem,
                    "sequence": unfinished_from_previous.sequence,
                    "image": unfinished_from_previous.image,
                    "choices": [
                        {
                            "label": choice.label,
                            "content": choice.content,
                        }
                        for choice in unfinished_from_previous.choices
                    ],
                    "missing_choice_labels": missing,
                }
            else:
                payload["unfinished_from_previous_page"] = unfinished_from_previous.stem

        return json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        )


def _document_markdown_from_blocks(blocks: list[DocumentBlock]) -> str:
    """Reading-order OCR text in extractor array order (do not sort by Y)."""
    parts: list[str] = []
    for block in blocks:
        text = (block.text or "").strip()
        if text and text not in {"[formula]", "[image]", "[table]", ":formula:"}:
            parts.append(text)
    return "\n".join(parts)[:80_000]


def _text_after_table(
    blocks: list[DocumentBlock],
    table_y0: float,
    page: int,
) -> str:
    """TEXT blocks sitting just under a table (often the real MCQ stem)."""
    paras = [
        block
        for block in blocks
        if block.page_number == page
        and block.block_type == BlockType.TEXT
        and block.bbox is not None
        and block.bbox.y > table_y0
    ]
    paras.sort(key=lambda block: block.bbox.y if block.bbox else 0.0)
    chunks: list[str] = []
    for block in paras:
        text = (block.text or "").strip()
        if not text:
            continue
        if _QUESTION_MARKER_RE.match(text):
            break
        if _CHOICE_LINE_RE.match(text) and chunks:
            break
        if text.startswith("|") and text.count("|") >= 2:
            continue
        chunks.append(text)
        if len(chunks) >= 3 or re.search(r"(?i)bằng\s*$|là\s*$|\?\s*$", text):
            break
        if block.bbox is not None and block.bbox.y > table_y0 + 0.25:
            break
    return " ".join(chunks).strip()


def enrich_table_stems(
    questions: list[StructuredQuestion],
    blocks: list[DocumentBlock],
    media_crops: list[CroppedMedia] | None = None,
) -> list[StructuredQuestion]:
    """Append OCR text under a table when the stem clearly ends before the question."""
    del media_crops  # reserved for future filename→block mapping
    table_blocks = [block for block in blocks if block.block_type == BlockType.TABLE]
    if not questions or not table_blocks:
        return questions

    out: list[StructuredQuestion] = []
    for question in questions:
        image = question.image or ""
        if not image.startswith("table_"):
            out.append(question)
            continue
        content = question.stem.rstrip()
        needs = bool(
            re.search(r"(?i)(sau|following)\s*:\s*$", content)
            or (
                re.search(r"(?i)ghép\s*nhóm", content)
                and not re.search(r"(?i)khoảng\s*biến\s*thiên|bằng\s*$", content)
            )
        )
        if not needs:
            out.append(question)
            continue
        follow = ""
        for table_block in table_blocks:
            y0 = table_block.bbox.y if table_block.bbox else 0.0
            candidate = _text_after_table(blocks, y0, table_block.page_number)
            if candidate and re.search(
                r"(?i)khoảng|biến\s*thiên|bằng|giá\s*trị", candidate
            ):
                follow = candidate
                break
            if candidate and not follow:
                follow = candidate
        if follow and follow not in content:
            out.append(question.model_copy(update={"stem": content + "\n\n" + follow}))
        else:
            out.append(question)
    return out


_PREFERRED_CANDIDATE_SOURCES = (
    CandidateSource.MATHPIX,
    CandidateSource.AZURE,
    CandidateSource.OMML,
    CandidateSource.PIX2TEX,
)


def _apply_cut_classifications(
    originals: list[StructuredQuestion],
    items: list[CutClassificationItem],
) -> list[StructuredQuestion]:
    """Keep parser stems and block ids; apply GPT type and any recovered choices."""
    applied: list[StructuredQuestion] = []
    pairs: list[tuple[StructuredQuestion, CutClassificationItem | None]]
    if len(items) == len(originals):
        pairs = [(orig, item) for orig, item in zip(originals, items, strict=True)]
    else:
        by_sequence: dict[int, CutClassificationItem] = {}
        leftover: list[CutClassificationItem] = []
        for c_item in items:
            if c_item.sequence is not None and c_item.sequence not in by_sequence:
                by_sequence[c_item.sequence] = c_item
            else:
                leftover.append(c_item)
        leftover_index = 0
        pairs = []
        for original in originals:
            selected_item: CutClassificationItem | None = None
            if original.sequence is not None:
                selected_item = by_sequence.pop(original.sequence, None)
            if selected_item is None and leftover_index < len(leftover):
                selected_item = leftover[leftover_index]
                leftover_index += 1
            pairs.append((original, selected_item))

    for original, item in pairs:
        if item is None:
            applied.append(original)
            continue
        choices = original.choices
        if item.choices:
            recovered = _to_question_choices(item.choices)
            if recovered:
                choices = recovered
        statements = list(original.statements)
        stem = original.stem
        if item.question_type == "essay":
            choices = []
            statements = []
        if item.question_type == "true_false":
            choices = []
            if not statements:
                lifted_stem, lifted = split_stem_statements(stem)
                if lifted:
                    stem = lifted_stem or stem
                    statements = lifted
        metadata = dict(original.metadata or {})
        metadata.pop("ambiguous", None)
        metadata["classified_by"] = "gpt"
        applied.append(
            original.model_copy(
                update={
                    "question_type": item.question_type,
                    "choices": choices,
                    "statements": statements,
                    "stem": stem,
                    "metadata": metadata,
                }
            )
        )
    return applied


def _to_question_statements(items: list[ExtractedStatement]) -> list[QuestionStatement]:
    statements: list[QuestionStatement] = []
    for item in items:
        label = item.id.strip().lower()[:1]
        content = normalize_math_delimiters_outside_tables(item.content.strip())
        if not label or not content:
            continue
        statements.append(
            QuestionStatement(
                id=label,
                content=content,
                is_correct=item.is_correct,
                source_block_ids=_to_uuids(item.source_block_ids),
            )
        )
    return statements


def _to_question_choices(items: list[ExtractedChoice]) -> list[QuestionChoice]:
    choices: list[QuestionChoice] = []
    for item in items:
        label = item.label.strip()
        content = normalize_math_delimiters_outside_tables(item.content.strip())
        if not label or not content:
            continue
        choices.append(
            QuestionChoice(
                label=label,
                content=content,
                source_block_ids=_to_uuids(item.source_block_ids),
            )
        )
    return choices


def _to_uuids(values: list[str]) -> list[UUID]:
    parsed: list[UUID] = []
    for raw in values:
        try:
            parsed.append(UUID(str(raw)))
        except (ValueError, TypeError):
            logger.warning("Ignoring invalid source_block_id from LLM")
    return parsed


def _normalize_answers(
    answers: list[str] | None,
    answer: str | None,
    question_type: str | None,
    choices: list[ExtractedChoice] | list[QuestionChoice],
) -> list[str]:
    if question_type in {"essay", "true_false"}:
        return []
    has_key = bool(answers) or bool((answer or "").strip())
    if question_type is None and not choices and not has_key:
        return []
    cleaned: list[str] = []
    for item in answers or []:
        label = str(item).strip().upper()[:1]
        if label and label.isalpha() and label not in cleaned:
            cleaned.append(label)
    if cleaned:
        return cleaned
    if answer:
        for part in re.split(r"[,;/|\s]+", answer.strip()):
            label = part.strip().upper()[:1]
            if label and label.isalpha() and label not in cleaned:
                cleaned.append(label)
    return cleaned


def _format_math_hint(raw: str, *, plain: bool) -> str:
    text = raw.strip()
    if plain or not text:
        return text
    if text.startswith("$") or text.startswith("\\("):
        return text
    return f"${text}$"


def _preferred_formula_hint(
    block: DocumentBlock,
    *,
    prefer_azure: bool = False,
) -> str | None:
    """Layout-independent hint; not a ground-truth formula value."""
    values_by_source: dict[CandidateSource, str] = {}
    for candidate in block.candidates:
        source = candidate.source
        if isinstance(source, str):
            try:
                source = CandidateSource(source)
            except ValueError:
                continue
        value = (candidate.value or "").strip()
        if not value or looks_like_ocr_garbage(value):
            continue
        if _FORMULA_PLACEHOLDER_RE.fullmatch(value):
            continue
        values_by_source.setdefault(source, candidate.value)
    order = (
        (
            CandidateSource.AZURE,
            CandidateSource.OMML,
            CandidateSource.PIX2TEX,
        )
        if prefer_azure
        else _PREFERRED_CANDIDATE_SOURCES
    )
    for source in order:
        selected_value = values_by_source.get(source)
        if selected_value:
            return selected_value
    text = (block.text or "").strip()
    if (
        text
        and not looks_like_ocr_garbage(text)
        and not _FORMULA_PLACEHOLDER_RE.fullmatch(text)
    ):
        return block.text
    return None


def _message_text_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
        return "\n".join(parts)
    return str(content)
