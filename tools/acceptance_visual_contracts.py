"""Load versioned, implementation-independent visual review contracts."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import cast

RULE_GROUPS = ("must_render", "must_hold", "must_not_reveal")


def contract_sha256(contract: dict[str, object]) -> str:
    """Hash one canonical contract, independent of JSON file formatting."""
    canonical = json.dumps(contract, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def rule_ids(contract: dict[str, object]) -> set[str]:
    """Return all rule identifiers in a validated contract."""
    return {
        rule["id"]
        for group in RULE_GROUPS
        for rule in cast(list[dict[str, str]], contract[group])
    }


def load_contracts(path: Path) -> dict[str, dict[str, object]]:
    """Reject malformed contracts before any review can be approved."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Visual contracts must map test_id to contract")
    contracts: dict[str, dict[str, object]] = {}
    for test_id, contract in raw.items():
        if not isinstance(contract, dict) or contract.get("test_id") != test_id:
            raise ValueError(f"Contract ID mismatch: {test_id}")
        if not isinstance(contract.get("version"), str) or not contract["version"]:
            raise ValueError(f"Missing contract version: {test_id}")
        if contract.get("review_state") not in {"draft", "reviewed"}:
            raise ValueError(f"Invalid contract review state: {test_id}")
        if contract.get("visual_role") not in {"none", "data"}:
            raise ValueError(f"Invalid visual role: {test_id}")
        status = contract.get("expected_status")
        if status not in {"SPEC_GENERATED", "NOT_REQUIRED"}:
            raise ValueError(f"Invalid expected status: {test_id}")
        if status == "NOT_REQUIRED" and contract.get("must_render") != []:
            raise ValueError(f"NOT_REQUIRED cannot require rendered objects: {test_id}")
        ids: set[str] = set()
        for group in RULE_GROUPS:
            rules = contract.get(group)
            if not isinstance(rules, list) or (group != "must_render" and not rules):
                raise ValueError(f"Missing {group}: {test_id}")
            if status == "SPEC_GENERATED" and group == "must_render" and not rules:
                raise ValueError(f"Missing rendered-object rules: {test_id}")
            for rule in rules:
                if not isinstance(rule, dict):
                    raise ValueError(f"Invalid rule in {test_id}")
                rule_id = rule.get("id")
                description = rule.get("description")
                if (
                    not isinstance(rule_id, str)
                    or not re.fullmatch(r"[A-Z][0-9]{2,}", rule_id)
                    or rule_id in ids
                    or not isinstance(description, str)
                    or not description.strip()
                ):
                    raise ValueError(f"Invalid or duplicate rule: {test_id}")
                ids.add(rule_id)
        contracts[test_id] = contract
    return contracts
