"""Does an edit of a question change what its figure must show?

The figure of a question is drawn from its construction: the hidden ``figure_source``
of a figure-data item, or the stem itself for a composite problem / illustration. An
edit that only rewords the text, changes the asked part, or fixes a typo keeps the
figure valid; an edit that adds, removes or moves a point, changes a measurement, or
adds a construction step (tangent, altitude...) needs a new figure.

The same rules run in the Backend (``FigureEditImpact.cs``) for manual edits.
"""

from __future__ import annotations

import re
import unicodedata

VISUAL_ROLE_DATA = "data"

_LATEX_COMMAND = re.compile(r"\\[A-Za-z]+")
_POINT_RUN = re.compile(r"(?<![A-Za-zÀ-ỹđĐ])((?:[A-Z](?:'|_?\d)?)+)(?![a-zà-ỹđ])")
_POINT = re.compile(r"[A-Z](?:'|_?\d)?")
_NUMBER = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?")
_MEASUREMENT = re.compile(
    r"[A-Z]{2}\s*=\s*(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s*(?:cm|dm|mm|m\b|°|độ|\^\s*\{?\s*\\circ)",
)
# Construction steps a figure draws. A new one in the stem means a new element on the figure.
CONSTRUCTION_KEYWORDS: tuple[str, ...] = (
    "tiếp tuyến",
    "cát tuyến",
    "đường cao",
    "trung tuyến",
    "phân giác",
    "trung điểm",
    "đường kính",
    "vuông góc",
    "song song",
    "hình chiếu",
    "nội tiếp",
    "ngoại tiếp",
    "nửa đường tròn",
    "tia đối",
    "trực tâm",
    "trọng tâm",
    "hình vuông",
    "hình chữ nhật",
    "hình bình hành",
    "hình thoi",
    "hình thang",
    "tam giác đều",
    "tam giác cân",
    "tam giác vuông",
    "cung nhỏ",
    "cung lớn",
)


def _plain(text: str | None) -> str:
    clean = unicodedata.normalize("NFC", text or "").replace("$", " ")
    return _LATEX_COMMAND.sub(" ", clean)


def points(text: str | None) -> set[str]:
    """Point names written in the text (A, B', H1, the letters of ABC...)."""
    found: set[str] = set()
    for run in _POINT_RUN.findall(_plain(text)):
        found.update(_POINT.findall(run))
    return found


def numbers(text: str | None) -> set[str]:
    """Every number written in the text, decimal comma normalized."""
    return {value.replace(",", ".") for value in _NUMBER.findall(_plain(text))}


def measurements(text: str | None) -> set[str]:
    """Numbers stated as a length or an angle ("OA = 13", "5 cm", "60°")."""
    values: set[str] = set()
    for match in _MEASUREMENT.finditer(_plain(text)):
        value = match.group(1) or match.group(2)
        values.add(value.replace(",", "."))
    return values


def keywords(text: str | None) -> set[str]:
    """Construction steps named in the text."""
    folded = re.sub(r"\s+", " ", _plain(text)).casefold()
    return {keyword for keyword in CONSTRUCTION_KEYWORDS if keyword in folded}


def _listed(items: set[str]) -> str:
    return ", ".join(sorted(items))


def figure_edit_reasons(
    old_stem: str | None,
    new_stem: str | None,
    figure_source: str | None = None,
    visual_role: str | None = None,
) -> list[str]:
    """Why the figure drawn for ``old_stem`` no longer fits ``new_stem`` ([] when it still does)."""
    from app.services.figure_ir.codec import summary_of

    source = summary_of(figure_source)  # never the JSON of a structured description
    old_points, new_points = points(old_stem), points(new_stem)
    figure_points = points(source)
    reasons: list[str] = []
    if visual_role == VISUAL_ROLE_DATA and source:
        # The student reads the data on the figure: only points or measurements the
        # figure does not show make it wrong.
        missing = new_points - figure_points - old_points
        if missing:
            reasons.append(f"Đề nhắc tới điểm {_listed(missing)} chưa có trên hình.")
        added = measurements(new_stem) - measurements(old_stem) - numbers(source)
        if added:
            reasons.append(
                f"Đề có số đo mới ({_listed(added)}) mà hình hiện tại không thể hiện."
            )
        return reasons

    added_points = new_points - old_points - figure_points
    removed_points = (
        old_points & figure_points if figure_points else old_points
    ) - new_points
    if added_points:
        reasons.append(f"Thêm điểm {_listed(added_points)}.")
    if removed_points:
        reasons.append(f"Bỏ điểm {_listed(removed_points)}.")
    old_numbers, new_numbers = numbers(old_stem), numbers(new_stem)
    if source:
        changed = (numbers(source) & old_numbers) - new_numbers
        changed |= new_numbers - old_numbers - numbers(source)
    else:
        changed = old_numbers ^ new_numbers
    if changed:
        reasons.append(f"Đổi số liệu ({_listed(changed)}).")
    old_keywords, new_keywords = keywords(old_stem), keywords(new_stem)
    added_steps = new_keywords - old_keywords
    removed_steps = (
        old_keywords & keywords(source) if source else old_keywords
    ) - new_keywords
    if added_steps or removed_steps:
        reasons.append(
            "Đổi bước dựng hình ("
            + _listed(
                {f"+{step}" for step in added_steps}
                | {f"-{step}" for step in removed_steps}
            )
            + ")."
        )
    return reasons


def same_construction(left: str | None, right: str | None) -> bool:
    """Two figure sources describe the same construction (spacing and $ ignored)."""

    def norm(text: str | None) -> str:
        return re.sub(r"\s+", " ", _plain(text)).strip().rstrip(".").casefold()

    return norm(left) == norm(right)
