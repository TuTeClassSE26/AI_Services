"""Exact decimal/UTF-16-key-order profile shared with Backend StemSnapshotProfile."""

import hashlib
import json
from decimal import Decimal
from typing import Any

PROFILE_ID = "stem-snapshot-draft-1"


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON property")
        result[key] = value
    return result


def load_wire(data: bytes | str) -> Any:
    """Decode JSON without duplicate properties or decimal precision loss."""
    return json.loads(
        data,
        parse_float=_decimal_token,
        object_pairs_hook=_unique_object,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite number")),
    )


def _decimal_token(token: str) -> Decimal:
    if len(token) > 100:
        raise ValueError("Number token exceeds profile limit")
    if "e" in token.lower() and abs(int(token.lower().split("e")[1])) > 100:
        raise ValueError("Number exponent exceeds profile limit")
    return Decimal(token)


def canonical_bytes(value: Any) -> bytes:
    """Match C# decimal range, string escaping and ordinal property ordering."""

    def encode(item: Any) -> str:
        if item is None:
            return "null"
        if isinstance(item, bool):
            return "true" if item else "false"
        if isinstance(item, str):
            return json.dumps(item, ensure_ascii=False, separators=(",", ":"))
        if isinstance(item, (int, Decimal, float)):
            number = Decimal(str(item))
            if not number.is_finite() or abs(number) > 9007199254740991:
                raise ValueError("Number outside profile range")
            text = format(number, "f")
            if "." in text:
                text = text.rstrip("0").rstrip(".")
            parts = text.lstrip("-").split(".")
            fraction = parts[1] if len(parts) == 2 else ""
            if (
                len(fraction) > 28
                or int(parts[0] + fraction) > 79228162514264337593543950335
            ):
                raise ValueError("Number not exactly representable as C# decimal")
            return "0" if number == 0 else text
        if isinstance(item, (list, tuple)):
            return "[" + ",".join(encode(v) for v in item) + "]"
        if isinstance(item, dict):
            keys = sorted(item, key=lambda key: key.encode("utf-16-be"))
            return (
                "{"
                + ",".join(encode(key) + ":" + encode(item[key]) for key in keys)
                + "}"
            )
        raise ValueError("Unsupported canonical value")

    return encode(value).encode("utf-8", errors="strict")


def canonical_hash(value: Any) -> str:
    """Return SHA-256 of the exact canonical bytes."""
    return hashlib.sha256(canonical_bytes(value)).hexdigest()
