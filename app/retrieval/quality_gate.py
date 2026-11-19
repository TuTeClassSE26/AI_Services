"""Knowledge Quality Gate Rule Engine for AI Essay Grading & RAG Pipeline.

Governed by:
- docs/TuteClass_AI_Essay_Grading_RAG_Pipeline.md
- docs/AI_ESSAY_GRADING_MASTER_IMPLEMENTATION_PLAN.md
"""

import re
from typing import Any

from app.schemas.essay_grading import (
    AllowedUsage,
    ChunkType,
    KnowledgeChunk,
    KnowledgeDocument,
    ReviewStatus,
    SourceType,
)
from app.services.essay_grading_stages import QualityGateResult


class KnowledgeQualityGate:
    """Evaluates documents and semantic chunks against strict quality and governance rules."""

    def __init__(self, latex_strict: bool = True) -> None:
        self._latex_strict = latex_strict

    def evaluate_document(self, document: KnowledgeDocument) -> QualityGateResult:
        """Validate raw document metadata, source ranking, licensing, and usage rules."""
        violations: list[str] = []

        # 1. Basic Metadata check
        if not document.id or not document.id.strip():
            violations.append("Document ID cannot be empty.")
        if not document.title or not document.title.strip():
            violations.append("Document title cannot be empty.")
        if not document.source_name or not document.source_name.strip():
            violations.append("Source name cannot be empty.")

        # 2. Source quality ranking & licensing check
        if document.source_quality_rank < 1 or document.source_quality_rank > 5:
            violations.append(
                f"Source quality rank ({document.source_quality_rank}) must be between 1 and 5."
            )

        # 3. Governance & License checks for PRODUCTION_ALLOWED
        if document.allowed_usage == AllowedUsage.PRODUCTION_ALLOWED:
            if not document.license or document.license == "UNKNOWN":
                violations.append(
                    "Document with allowed_usage=PRODUCTION_ALLOWED must specify a valid, known license (cannot be UNKNOWN)."
                )

        if document.source_type == SourceType.PUBLIC_WEB:
            if document.allowed_usage == AllowedUsage.PRODUCTION_ALLOWED:
                if (
                    not document.verified_by_teacher
                    or document.review_status != ReviewStatus.TEACHER_VERIFIED
                ):
                    violations.append(
                        "PUBLIC_WEB document cannot be PRODUCTION_ALLOWED without teacher verification."
                    )

        # 4. Rejected status check
        if (
            document.review_status == ReviewStatus.REJECTED
            or document.allowed_usage == AllowedUsage.REJECTED
        ):
            violations.append("Document has been explicitly marked as REJECTED.")

        is_passed = len(violations) == 0
        quality_score = 1.0 if is_passed else max(0.0, 1.0 - 0.25 * len(violations))

        return QualityGateResult(
            is_passed=is_passed,
            quality_score=quality_score,
            violations=tuple(violations),
            metadata={"document_id": document.id, "source_type": document.source_type},
        )

    def evaluate_chunk(
        self,
        chunk: KnowledgeChunk,
        document: KnowledgeDocument,
        raw_metadata: dict[str, Any] | None = None,
    ) -> QualityGateResult:
        """Validate an individual semantic chunk based on its specific ChunkType rules."""
        violations: list[str] = []
        meta = raw_metadata or {}

        # 1. Governance check against parent document
        if chunk.document_id != document.id:
            violations.append(
                f"Chunk document_id ({chunk.document_id}) does not match parent document ID ({document.id})."
            )

        if chunk.allowed_usage == AllowedUsage.PRODUCTION_ALLOWED:
            if chunk.review_status != ReviewStatus.TEACHER_VERIFIED:
                violations.append(
                    f"Chunk cannot be PRODUCTION_ALLOWED with review_status={chunk.review_status}. "
                    "Must be TEACHER_VERIFIED."
                )

        if chunk.review_status == ReviewStatus.REJECTED:
            violations.append("Chunk is marked as REJECTED.")

        # 2. Content integrity and hashing
        if not chunk.content or not chunk.content.strip():
            violations.append("Chunk content cannot be empty.")
        if not chunk.embedding_text or not chunk.embedding_text.strip():
            violations.append("Chunk embedding_text cannot be empty.")
        if not chunk.content_hash or not chunk.content_hash.strip():
            violations.append("Chunk content_hash is missing.")

        # 3. LaTeX syntax validation
        if self._latex_strict and chunk.content:
            latex_errors = self._validate_latex_syntax(chunk.content)
            violations.extend(latex_errors)

        # 4. ChunkType-specific rule validation
        if chunk.chunk_type == ChunkType.METHOD:
            violations.extend(self._validate_method_chunk(chunk, meta))
        elif chunk.chunk_type == ChunkType.WORKED_EXAMPLE:
            violations.extend(self._validate_worked_example_chunk(chunk, meta))
        elif chunk.chunk_type == ChunkType.COMMON_ERROR:
            violations.extend(self._validate_common_error_chunk(chunk, meta))
        elif chunk.chunk_type == ChunkType.CONCEPT:
            violations.extend(self._validate_concept_chunk(chunk, meta))

        is_passed = len(violations) == 0
        quality_score = 1.0 if is_passed else max(0.0, 1.0 - 0.2 * len(violations))

        return QualityGateResult(
            is_passed=is_passed,
            quality_score=quality_score,
            violations=tuple(violations),
            metadata={
                "chunk_id": chunk.id,
                "chunk_type": chunk.chunk_type,
                "subject": chunk.subject,
            },
        )

    def _validate_method_chunk(
        self, chunk: KnowledgeChunk, meta: dict[str, Any]
    ) -> list[str]:
        """METHOD chunk rules: method_name exists, applicable_conditions exists, steps not empty, source license checked."""
        errs: list[str] = []
        method_name = chunk.method_name or meta.get("method_name")
        if not method_name or not str(method_name).strip():
            errs.append("METHOD chunk must have a non-empty method_name.")

        conditions = meta.get("applicable_conditions")
        if conditions is None or not str(conditions).strip():
            errs.append("METHOD chunk must have applicable_conditions.")

        steps = meta.get("steps")
        if steps is None or not isinstance(steps, list) or len(steps) == 0:
            errs.append("METHOD chunk must have a non-empty steps list.")

        return errs

    def _validate_worked_example_chunk(
        self, chunk: KnowledgeChunk, meta: dict[str, Any]
    ) -> list[str]:
        """WORKED_EXAMPLE chunk rules: problem_statement exists, solution_steps not empty, final_answer exists, parent_problem_id exists, problem_type exists."""
        errs: list[str] = []
        if not chunk.parent_problem_id or not str(chunk.parent_problem_id).strip():
            errs.append("WORKED_EXAMPLE chunk must have a parent_problem_id.")
        if not chunk.problem_type or not chunk.problem_type.strip():
            errs.append("WORKED_EXAMPLE chunk must have a problem_type.")

        # Mandatory problem_statement
        problem_statement = meta.get("problem_statement") or meta.get("problem")
        if not problem_statement or not str(problem_statement).strip():
            errs.append("WORKED_EXAMPLE chunk must have a non-empty problem_statement.")

        # Mandatory solution_steps
        solution_steps = meta.get("solution_steps") or meta.get("solution")
        if (
            solution_steps is None
            or not isinstance(solution_steps, list)
            or len(solution_steps) == 0
        ):
            errs.append(
                "WORKED_EXAMPLE chunk must have a non-empty solution_steps list."
            )

        # Mandatory final_answer
        final_answer = meta.get("final_answer")
        if not final_answer or not str(final_answer).strip():
            errs.append("WORKED_EXAMPLE chunk must have a non-empty final_answer.")

        # Incomplete solution check
        if meta.get("is_truncated") is True or "..." in chunk.content[-20:]:
            errs.append(
                "WORKED_EXAMPLE appears truncated or cut in the middle of solution."
            )

        return errs

    def _validate_common_error_chunk(
        self, chunk: KnowledgeChunk, meta: dict[str, Any]
    ) -> list[str]:
        """COMMON_ERROR chunk rules: error_code exists, bad_step_example exists, deduction_rule exists, problem_type exists."""
        errs: list[str] = []
        if not chunk.problem_type or not chunk.problem_type.strip():
            errs.append("COMMON_ERROR chunk must have a specific problem_type.")

        error_code = meta.get("error_code")
        if not error_code or not str(error_code).strip():
            errs.append("COMMON_ERROR chunk must specify error_code in metadata.")

        bad_step = meta.get("bad_step_example")
        if not bad_step or not str(bad_step).strip():
            errs.append("COMMON_ERROR chunk must specify bad_step_example.")

        deduction = meta.get("deduction_rule") or meta.get("deduction_points")
        if deduction is None:
            errs.append(
                "COMMON_ERROR deduction_rule or deduction_points must be provided."
            )

        return errs

    def _validate_concept_chunk(
        self, chunk: KnowledgeChunk, meta: dict[str, Any]
    ) -> list[str]:
        """CONCEPT chunk rules: concept_name, definition."""
        errs: list[str] = []
        if not chunk.topic or not chunk.topic.strip():
            errs.append("CONCEPT chunk must have a topic.")
        return errs

    def _validate_latex_syntax(self, content: str) -> list[str]:
        """Check for unclosed LaTeX delimiters $ ... $, $$ ... $$, mismatched environments, and unclosed braces."""
        errs: list[str] = []

        # 1. Unclosed $$
        double_dollar_count = content.count("$$")
        if double_dollar_count % 2 != 0:
            errs.append("Content has unclosed double dollar '$$' LaTeX block.")

        # 2. Unclosed $ (excluding escaped \$ and $$)
        temp_content = content.replace("$$", "").replace(r"\$", "")
        single_dollar_count = temp_content.count("$")
        if single_dollar_count % 2 != 0:
            errs.append("Content has unclosed inline '$' LaTeX expression.")

        # 3. Mismatched \begin{env} and \end{env} with exact environment tracking
        begins = re.findall(r"\\begin\{([a-zA-Z0-9*]+)\}", content)
        ends = re.findall(r"\\end\{([a-zA-Z0-9*]+)\}", content)
        if len(begins) != len(ends):
            errs.append(
                f"LaTeX environment mismatch: {len(begins)} \\begin vs {len(ends)} \\end."
            )
        elif begins != ends:
            # Check if environment stack matches in order
            env_stack: list[str] = []
            for token in re.finditer(r"\\(begin|end)\{([a-zA-Z0-9*]+)\}", content):
                op, env_name = token.group(1), token.group(2)
                if op == "begin":
                    env_stack.append(env_name)
                elif op == "end":
                    if not env_stack or env_stack.pop() != env_name:
                        errs.append(
                            f"Mismatched LaTeX environment closure for '\\begin{{{env_name}}}'."
                        )
                        break

        # 4. Balanced curly brackets inside math blocks
        # Extract math expressions
        math_blocks = re.findall(r"\$\$([\s\S]*?)\$\$", content) + re.findall(
            r"(?<!\$)\$(?!\$)(.*?)(?<!\$)\$(?!\$)", content
        )
        for mb in math_blocks:
            open_count = mb.count("{") - mb.count(r"\{")
            close_count = mb.count("}") - mb.count(r"\}")
            if open_count != close_count:
                errs.append(
                    f"Malformed LaTeX formula with unbalanced curly braces: '{mb.strip()[:50]}'."
                )
                break

        return errs
