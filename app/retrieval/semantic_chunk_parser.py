"""Semantic chunking and structure extraction for raw documents and markdown.

Extracts structured domain items (METHOD, WORKED_EXAMPLE, COMMON_ERROR, CONCEPT)
from raw markdown, sectioned textbooks, or JSON content with confidence scoring.
"""

import json
import re
from dataclasses import dataclass
from typing import Any

from app.core.exceptions import JobValidationError
from app.schemas.essay_grading import ChunkType


@dataclass(frozen=True, slots=True)
class ParsedSectionResult:
    """Represents a structured semantic item extracted from raw text with parse confidence."""

    raw_item: dict[str, Any]
    chunk_type: ChunkType
    confidence: float
    source_segment: str


class SemanticChunkParser:
    """Modular parser that turns noisy or structured text into high-quality raw item dictionaries."""

    def parse(self, raw_text: str) -> list[dict[str, Any]]:
        """Parse raw text (JSON string, YAML or structured sections) into raw item dictionaries."""
        text = raw_text.strip()
        if text.startswith("{") or text.startswith("["):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return parsed
                if isinstance(parsed, dict):
                    # Check if dictionary contains sections or items
                    return parsed.get("sections") or parsed.get("items") or [parsed]
            except json.JSONDecodeError as error:
                raise JobValidationError("Invalid structured knowledge JSON") from error

        # Semantic Section Parser for Structured Markdown / Text (METHOD, WORKED_EXAMPLE, COMMON_ERROR)
        items: list[dict[str, Any]] = []
        raw_sections = re.split(r"(?:\r?\n)\s*(?:---+|===+)\s*(?:\r?\n)", text)
        for idx, sec in enumerate(raw_sections):
            sec_clean = sec.strip()
            if not sec_clean:
                continue

            parsed_res = self._parse_section(sec_clean, idx)
            items.append(parsed_res.raw_item)

        return items

    def _parse_section(self, sec_clean: str, idx: int) -> ParsedSectionResult:
        # Detect chunk type and extract components
        is_method = (
            "TYPE: METHOD" in sec_clean
            or "Phương pháp:" in sec_clean
            or "## Phương pháp" in sec_clean
        )
        is_error = "TYPE: COMMON_ERROR" in sec_clean or "Lỗi thường gặp:" in sec_clean

        if is_method:
            method_name_match = re.search(
                r"(?:Phương pháp|Method):\s*([^\n]+)", sec_clean
            )
            method_name = (
                method_name_match.group(1).strip() if method_name_match else None
            )

            cond_match = re.search(
                r"(?:Điều kiện|Applicable Conditions):\s*([^\n]+)", sec_clean
            )
            conditions = cond_match.group(1).strip() if cond_match else None

            # Extract numbered steps: 1. ..., 2. ...
            steps = re.findall(r"^\s*\d+\.\s*(.+)$", sec_clean, flags=re.MULTILINE)
            if not steps:
                # If no numbered steps, check if lines exist after headers
                raw_lines = [
                    s.strip()
                    for s in sec_clean.split("\n")
                    if s.strip()
                    and not s.startswith("#")
                    and not s.startswith("Điều kiện:")
                    and not s.startswith("Phương pháp:")
                ]
                steps = raw_lines if raw_lines else []

            missing_fields = []
            if not conditions:
                missing_fields.append("applicable_conditions")
            if not steps:
                missing_fields.append("steps")
            if not method_name:
                missing_fields.append("method_name")
                missing_fields.append("problem_type")

            raw_item: dict[str, Any] = {
                "id": f"raw_method_{idx + 1}",
                "problem_type": f"Phương pháp: {method_name}" if method_name else None,
                "chunk_type": ChunkType.METHOD.value,
                "method_name": method_name,
                "applicable_conditions": conditions,
                "steps": steps,
                "content": sec_clean,
                "missing_fields": missing_fields,
            }
            confidence = 0.5
            if method_name:
                confidence += 0.25
            if conditions:
                confidence += 0.15
            if steps:
                confidence += 0.10

            return ParsedSectionResult(
                raw_item=raw_item,
                chunk_type=ChunkType.METHOD,
                confidence=min(1.0, confidence),
                source_segment=sec_clean,
            )
        elif is_error:
            prob_type_match = re.search(
                r"(?:##\s*(?:Lỗi thường gặp|Lỗi sai|Common Error|Dạng bài|Problem Type):\s*([^\n]+)|(?:Dạng bài|Problem Type):\s*([^\n]+))",
                sec_clean,
            )
            problem_type = None
            if prob_type_match:
                extracted = (
                    prob_type_match.group(1) or prob_type_match.group(2) or ""
                ).strip()
                if (
                    extracted
                    and not extracted.lower().startswith("lỗi sai")
                    and not extracted.lower().startswith("lỗi thường gặp")
                ):
                    problem_type = extracted
                elif extracted:
                    problem_type = extracted

            code_match = re.search(r"(?:Mã lỗi|Error Code):\s*([^\n]+)", sec_clean)
            err_code = code_match.group(1).strip() if code_match else None

            bad_match = re.search(r"(?:Bước sai|Bad Step):\s*([^\n]+)", sec_clean)
            bad_step = bad_match.group(1).strip() if bad_match else None

            deduct_match = re.search(r"(?:Trừ điểm|Deduction):\s*([^\n]+)", sec_clean)
            deduction_rule = (
                deduct_match.group(1).strip() if deduct_match else "-0.5 điểm"
            )

            missing_fields = []
            if not err_code:
                missing_fields.append("error_code")
            if not bad_step:
                missing_fields.append("bad_step_example")
            if not problem_type:
                missing_fields.append("problem_type")

            raw_item = {
                "id": f"raw_error_{idx + 1}",
                "problem_type": problem_type,
                "chunk_type": ChunkType.COMMON_ERROR.value,
                "error_code": err_code,
                "bad_step_example": bad_step,
                "deduction_rule": deduction_rule,
                "content": sec_clean,
                "missing_fields": missing_fields,
            }
            confidence = 0.3
            if err_code:
                confidence += 0.25
            if bad_step:
                confidence += 0.25
            if problem_type:
                confidence += 0.20

            return ParsedSectionResult(
                raw_item=raw_item,
                chunk_type=ChunkType.COMMON_ERROR,
                confidence=min(1.0, confidence),
                source_segment=sec_clean,
            )
        else:
            # WORKED_EXAMPLE parsing
            prob_type_match = re.search(
                r"(?:##\s*(?:Bài toán|Dạng bài|Problem Type):\s*([^\n]+)|(?:Dạng bài|Problem Type):\s*([^\n]+))",
                sec_clean,
            )
            problem_type = None
            if prob_type_match:
                problem_type = (
                    prob_type_match.group(1) or prob_type_match.group(2) or ""
                ).strip() or None

            prob_match = re.search(
                r"(?:Đề bài|Problem|Bài toán):\s*([^\n]+)", sec_clean
            )
            prob_stmt = prob_match.group(1).strip() if prob_match else None

            ans_match = re.search(
                r"(?:Đáp án|Kết luận|Final Answer):\s*([^\n]+)", sec_clean
            )
            final_ans = ans_match.group(1).strip() if ans_match else None

            # Extract solution lines (e.g. 1. step, - step, or lines after problem)
            steps = re.findall(
                r"^\s*(?:\d+\.|\-|\*)\s*(.+)$", sec_clean, flags=re.MULTILINE
            )
            if not steps:
                raw_lines = [
                    s.strip()
                    for s in sec_clean.split("\n")
                    if s.strip()
                    and not s.startswith("#")
                    and not s.startswith("Đề bài:")
                    and not s.startswith("Đáp án:")
                ]
                steps = raw_lines if raw_lines else []

            missing_fields = []
            if not prob_stmt:
                missing_fields.append("problem_statement")
            if not steps:
                missing_fields.append("solution_steps")
            if not final_ans:
                missing_fields.append("final_answer")
            if not problem_type:
                missing_fields.append("problem_type")

            raw_item = {
                "id": f"raw_we_{idx + 1}",
                "parent_problem_id": f"prob_raw_{idx + 1}" if prob_stmt else None,
                "problem_type": problem_type,
                "chunk_type": ChunkType.WORKED_EXAMPLE.value,
                "problem_statement": prob_stmt,
                "solution_steps": steps,
                "final_answer": final_ans,
                "content": sec_clean,
                "missing_fields": missing_fields,
            }
            confidence = 0.2
            if prob_stmt:
                confidence += 0.3
            if final_ans:
                confidence += 0.3
            if steps:
                confidence += 0.2

            return ParsedSectionResult(
                raw_item=raw_item,
                chunk_type=ChunkType.WORKED_EXAMPLE,
                confidence=min(1.0, confidence),
                source_segment=sec_clean,
            )
