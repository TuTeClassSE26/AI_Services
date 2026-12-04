"""Bring hand-made seed rubric items to the shape ``DistilledRubricDocument`` reads.

Seed files come from several LLM runs and do not share one exact layout. This
module only renames or fills fields; it never invents grading content. It is
used by the seed sync alone, so the HTTP rubric contracts stay strict.
"""

from __future__ import annotations

import copy
from typing import Any


def _as_text_list(value: Any) -> list[str]:
    """Return a list of non-empty strings from a string, a list, or nothing."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return [str(value)]


def _first_text(cp: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = cp.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def normalize_checkpoint(cp: dict[str, Any], index: int) -> dict[str, Any]:
    """Map the checkpoint layouts found in the seed data to the canonical one.

    Known layouts: ``name``/``expected_outcome`` (canonical),
    ``step_description``/``expected_output``, ``step_description`` alone,
    ``description`` (+ ``checkpoint_id``), and ``sub_goal``/``criterion``/
    ``key_indicators``. Score fields (``points``, ``sub_points``) are dropped
    because scores are scaled at runtime.
    """
    out = dict(cp)
    step_order = cp.get("step_order", cp.get("step"))
    out["step_order"] = (
        step_order if isinstance(step_order, int) and step_order >= 1 else index + 1
    )

    outcome = _first_text(
        cp,
        "expected_outcome",
        "expected_output",
        "criterion",
        "description",
        "step_description",
    )
    name = _first_text(cp, "name", "sub_goal")
    if not name and cp.get("expected_output"):
        name = _first_text(cp, "step_description")
    if not name:
        name = f"Bước {out['step_order']}"
    out["name"] = name
    out["expected_outcome"] = outcome

    indicators = _as_text_list(cp.get("key_indicators"))
    if indicators and not cp.get("criteria"):
        out["criteria"] = "; ".join(indicators)
    out.setdefault("is_mandatory", True)
    for key in ("points", "sub_points", "max_score"):
        out.pop(key, None)
    return out


def normalize_seed_item(item: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of one seed item in the canonical seed layout."""
    doc = copy.deepcopy(item)
    doc.pop("", None)
    metadata = doc.setdefault("metadata", {})

    if not doc.get("id") and metadata.get("id"):
        doc["id"] = metadata["id"]
    metadata.pop("id", None)
    if not metadata.get("question_type"):
        metadata["question_type"] = (
            "mcq" if doc.get("raw_data", {}).get("options") else "essay"
        )

    if not isinstance(doc.get("search_context"), dict):
        doc["search_context"] = {}

    rubric = doc.setdefault("distilled_rubric", {})
    pitfalls = rubric.get("common_pitfalls", rubric.get("pitfalls"))
    rubric["common_pitfalls"] = _as_text_list(pitfalls)
    rubric.pop("pitfalls", None)
    rubric["strategy_steps"] = _as_text_list(rubric.get("strategy_steps"))

    for method in rubric.get("methods") or []:
        method["checkpoints"] = [
            normalize_checkpoint(cp, index)
            for index, cp in enumerate(method.get("checkpoints") or [])
            if isinstance(cp, dict)
        ]
    return doc
