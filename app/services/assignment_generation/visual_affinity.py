"""Choose which blueprint slots carry their data in a generated figure."""

from __future__ import annotations

import math
import re
import unicodedata
from enum import StrEnum

from app.schemas.assignment_generation import (
    Difficulty,
    QuestionBlueprint,
    QuestionKind,
    VisualRole,
)
from app.services.assignment_generation.curriculum.profile import MIN_VISUAL_GRADE
from app.services.assignment_generation.figures.catalog import (
    FIGURE_FAMILIES,
    GENERIC_TOPIC_ASCII,
)
from app.services.assignment_generation.text_fold import fold


class VisualAffinity(StrEnum):
    """How strongly a topic depends on reading a figure."""

    NONE = "none"
    OPTIONAL = "optional"
    REQUIRED = "required"


_REQUIRED_RULES_ASCII: tuple[tuple[str, str], ...] = (
    (r"bang\s+bien\s+thien", "variation_table"),
    (r"bang\s+xet\s+dau", "sign_table"),
    (r"do\s+thi", "function_graph"),
)

# Plane geometry (grades 8-10): these lessons are taught and examined on a drawing.
# Trigonometric/unit circles and circle equations in Oxy belong to other families.
_NOT_PLANE_ASCII = re.compile(
    r"luong\s+giac\s+cua\s+goc\s+luong\s+giac|duong\s+tron\s+luong\s+giac|"
    r"duong\s+tron\s+don\s+vi|phuong\s+trinh\s+duong\s+tron|\boxyz?\b|"
    r"toa\s+do|khong\s+gian|hinh\s+tru|hinh\s+non|hinh\s+cau|mat\s+cau"
)
_PLANE_GEOMETRY_ASCII = re.compile(
    r"tiep\s+tuyen\s+(?:cua\s+)?duong\s+tron|tiep\s+tuyen|goc\s+noi\s+tiep|"
    r"tu\s+giac\s+noi\s+tiep|duong\s+tron\s+(?:ngoai|noi)\s+tiep|goc\s+o\s+tam|"
    r"so\s+do\s+cung|\bday\s+(?:cung|cua\s+duong\s+tron)|vi\s+tri\s+tuong\s+doi|"
    r"duong\s+tron|cung\s+va\s+day|hai\s+tiep\s+tuyen\s+cat\s+nhau|"
    r"he\s+thuc\s+(?:ve\s+)?(?:canh\s+va\s+)?(?:duong\s+cao|goc)|"
    r"he\s+thuc\s+luong\s+trong\s+tam\s+giac\s+vuong|ti\s+so\s+luong\s+giac|"
    r"tam\s+giac\s+dong\s+dang|dong\s+dang|dinh\s+(?:li|ly)\s+(?:thales|ta-?let|pythagore|py-?ta-?go)|"
    r"duong\s+trung\s+binh|tinh\s+chat\s+(?:duong\s+)?phan\s+giac|"
    r"hinh\s+binh\s+hanh|hinh\s+chu\s+nhat|hinh\s+thoi|hinh\s+vuong|hinh\s+thang|tu\s+giac|"
    # "trọng tâm" folds to "trong tam", like "trong tam giác" (in a triangle): not that one.
    r"truc\s+tam|\btrong\s+tam\b(?!\s+giac)|duong\s+cao|trung\s+tuyen|giai\s+tam\s+giac\s+vuong"
)

# Solids of revolution (grade 9 chapter X, grade 12 "khối tròn xoay"), not sphere equations in Oxyz.
_ROUND_SOLID_ASCII = re.compile(
    r"hinh\s+(?:tru|non|cau)\b|khoi\s+(?:tru|non|cau|tron\s+xoay)|mat\s+cau|"
    r"hinh\s+khoi\s+trong\s+thuc\s+tien|mat\s+(?:tru|non)\b"
)
_NOT_ROUND_SOLID_ASCII = re.compile(r"\boxyz\b|toa\s+do|phuong\s+trinh")

_OPTIONAL_RULES_ASCII: tuple[tuple[str, str], ...] = (
    (
        r"hinh\s+chop|lang\s+tru|tu\s+dien|hinh\s+hop|hinh\s+lap\s+phuong",
        "solid_geometry",
    ),
    (r"mien\s+nghiem|bat\s+phuong\s+trinh\s+bac\s+nhat\s+hai\s+an", "linear_region"),
    (
        r"\boxy\b|mat\s+phang\s+toa\s+do|toa\s+do\s+(?:cua\s+)?(?:diem|vect)",
        "coordinate_plane",
    ),
    (r"so\s+phan\s+tu|luc\s+luong\s+tap\s+hop", "venn_cardinality"),
    (r"so\s+do\s+venn|bieu\s+do\s+venn", "venn_diagram"),
    (r"truc\s+so|nua\s+khoang|tap\s+hop\s+so|cac\s+khoang", "number_line"),
    # Grade 9 "Hàm số y = ax² (a ≠ 0)" is the parabola chapter.
    (
        r"parabol|ham\s+so\s+bac\s+hai|y\s*=\s*ax\s*(?:\^\s*\{?\s*2|²)",
        "function_graph",
    ),
    # Grade 10 "Hệ thức lượng trong tam giác": drawn as a plane construction, so the
    # construction grammar, the level gate and the measured answer apply as in grade 9.
    (
        r"giai\s+tam\s+giac|he\s+thuc\s+luong|dinh\s+(?:li|ly)\s+(?:sin|co\s*-?\s*sin)",
        "plane_geometry",
    ),
)

# Chapters drawn by the generic renderers (figure_ir), checked before the plane-geometry
# rules so that "vị trí tương đối", "khoảng cách", "góc" of coordinates or space go there.
_SPACE_COORDINATE_ASCII = re.compile(
    r"\boxyz\b|(?:he\s+truc\s+)?toa\s+do\s+trong\s+khong\s+gian|"
    r"phuong\s+trinh\s+(?:cua\s+)?(?:mat\s+phang|mat\s+cau|duong\s+thang\s+trong\s+khong\s+gian)|"
    r"vec\s*-?\s*to\s+(?:va\s+he\s+truc\s+toa\s+do\s+)?trong\s+khong\s+gian"
)
_INTEGRAL_AREA_ASCII = re.compile(
    r"ung\s+dung\s+(?:hinh\s+hoc\s+)?(?:cua\s+)?tich\s+phan|dien\s+tich\s+hinh\s+phang|"
    r"the\s+tich\s+(?:cua\s+)?(?:khoi|vat\s+the)\s+tron\s+xoay|tich\s+phan.*(?:dien\s+tich|the\s+tich)"
)
_PLANE_COORDINATE_ASCII = re.compile(
    r"phuong\s+trinh\s+(?:tong\s+quat\s+|tham\s+so\s+)?(?:cua\s+)?duong\s+thang|"
    r"phuong\s+trinh\s+(?:cua\s+)?duong\s+tron|\belip\b|\bhypebol|duong\s+conic|ba\s+duong\s+conic|"
    r"toa\s+do\s+trong\s+mat\s+phang|phuong\s+phap\s+toa\s+do"
)
_PLANE_VECTOR_ASCII = re.compile(
    r"\bvec\s*-?\s*to\b|tich\s+vo\s+huong|tong\s+va\s+hieu\s+(?:cua\s+)?hai\s+vec"
)
_SPACE_GEOMETRY_ASCII = re.compile(
    r"quan\s+he\s+(?:song\s+song|vuong\s+goc)|trong\s+khong\s+gian|"
    r"duong\s+thang\s+va\s+mat\s+phang|hai\s+mat\s+phang|nhi\s+dien|"
    r"phep\s+chieu\s+(?:song\s+song|vuong\s+goc)|"
    r"the\s+tich\s+(?:cua\s+)?(?:khoi\s+)?(?:chop|lang\s+tru|hop|da\s+dien)|"
    r"goc\s+giua\s+(?:duong\s+thang\s+va\s+mat\s+phang|hai\s+mat\s+phang)|khoi\s+da\s+dien"
)


def _generic_family(folded: str) -> tuple[VisualAffinity, str] | None:
    """Topics of the chapters drawn from a structured description."""
    if _SPACE_COORDINATE_ASCII.search(folded):
        return VisualAffinity.OPTIONAL, "coordinate_space"
    if _INTEGRAL_AREA_ASCII.search(folded):
        return VisualAffinity.REQUIRED, "function_graph"
    if _PLANE_COORDINATE_ASCII.search(folded):
        return VisualAffinity.OPTIONAL, "coordinate_plane"
    if _SPACE_GEOMETRY_ASCII.search(folded):
        return VisualAffinity.REQUIRED, "solid_geometry"
    if _PLANE_VECTOR_ASCII.search(folded):
        return VisualAffinity.OPTIONAL, "coordinate_plane"
    return None


_READ_FROM_FIGURE_ASCII = re.compile(
    r"(?:dua\s+(?:vao|tren)|quan\s+sat|nhin\s+vao|doc|chi\s+ra)[^.;]{0,40}?"
    r"(?:hinh|do\s+thi|bang)"
)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).casefold()


def is_math_subject(subject: str) -> bool:
    """Figures are drawn only by the math templates."""
    folded = fold(subject)
    return bool(re.search(r"\btoan\b|\bmath", folded))


def classify_topic(topic: str) -> tuple[VisualAffinity, str | None]:
    """Score one slot topic and name the figure family it would use."""
    folded = fold(topic)
    for pattern, family in _REQUIRED_RULES_ASCII:
        if re.search(pattern, folded):
            return VisualAffinity.REQUIRED, family
    generic = _generic_family(folded)
    if generic is not None:
        affinity, family = generic
        if affinity == VisualAffinity.OPTIONAL and _READ_FROM_FIGURE_ASCII.search(
            folded
        ):
            affinity = VisualAffinity.REQUIRED
        return affinity, family
    if _PLANE_GEOMETRY_ASCII.search(folded) and not _NOT_PLANE_ASCII.search(folded):
        return VisualAffinity.REQUIRED, "plane_geometry"
    if _ROUND_SOLID_ASCII.search(folded) and not _NOT_ROUND_SOLID_ASCII.search(folded):
        return VisualAffinity.REQUIRED, "round_solid"
    skip_plane = bool(re.search(r"\boxyz\b", folded))
    optional_family = next(
        (
            family
            for pattern, family in _OPTIONAL_RULES_ASCII
            if not (skip_plane and family == "coordinate_plane")
            and re.search(pattern, folded)
        ),
        None,
    )
    if optional_family is None:
        return VisualAffinity.NONE, None
    if _READ_FROM_FIGURE_ASCII.search(folded):
        return VisualAffinity.REQUIRED, optional_family
    return VisualAffinity.OPTIONAL, optional_family


# Families whose easy items are naturally read off the figure (a graph, a table, a diagram).
READING_FAMILIES = frozenset(
    {
        "variation_table",
        "sign_table",
        "function_graph",
        "number_line",
        "venn_diagram",
        "venn_cardinality",
        "coordinate_plane",
        "linear_region",
    }
)
# Each figure costs several model calls and a render: bound the work for one assignment.
MAX_FIGURES_PER_ASSIGNMENT = 8
# A test on one drawing chapter (e.g. "Đường tròn", grade 9) is mostly figure items: the bound
# grows with the test, up to this many figures.
MAX_FIGURES_FOCUSED_ASSIGNMENT = 16
# Share of slots on drawing topics from which the test counts as a geometry/graph test.
FOCUSED_DRAWING_SHARE = 0.6

_DIFFICULTY_RANK = {
    Difficulty.VERY_HARD: 0,
    Difficulty.HARD: 1,
    Difficulty.MEDIUM: 2,
    Difficulty.EASY: 3,
}
_KIND_RANK = {QuestionKind.ESSAY: 0, QuestionKind.MCQ: 1, QuestionKind.TRUE_FALSE: 2}


def slot_place(slot: QuestionBlueprint, chapter: str | None) -> tuple[str | None, str]:
    """Where a slot sits in the curriculum: its chapter and its most specific topic.

    Args:
        slot: The slot; its own chapter and lesson win when the request names them.
        chapter: Chapter of the whole request (several chapters may be joined by "; ").

    Returns:
        (chapter, topic): the slot's chapter, else the request's; the slot's lesson, else
        its topic.
    """
    return slot.chapter or chapter, slot.lesson or slot.topic


def _slot_family(
    slot: QuestionBlueprint, chapter: str | None
) -> tuple[VisualAffinity, str | None]:
    chapter = slot.chapter or chapter
    affinity, family = classify_topic(slot.topic)
    if family is None and slot.lesson:
        # A requirement sentence ("Tính được ...") may name no figure; its lesson does.
        affinity, family = classify_topic(slot.lesson)
    if family is None and chapter and GENERIC_TOPIC_ASCII.search(fold(slot.topic)):
        affinity, family = classify_topic(chapter)
    chapter_generic = _generic_family(fold(chapter)) if chapter else None
    if (
        chapter_generic is not None
        and _generic_family(fold(slot.topic)) is None
        and family in (None, "plane_geometry", "general_triangle", "round_solid")
    ):
        # "Vị trí tương đối", "Góc", "Khoảng cách" mean coordinates or space in these chapters.
        chapter_affinity, family = chapter_generic
        if affinity == VisualAffinity.NONE:
            affinity = chapter_affinity
    if family is not None and family not in FIGURE_FAMILIES:
        return VisualAffinity.NONE, None
    return affinity, family


def _priority(slot: QuestionBlueprint) -> tuple[int, int, int]:
    return (
        _DIFFICULTY_RANK.get(slot.difficulty, 3),
        _KIND_RANK.get(slot.question_type, 2),
        slot.sequence,
    )


def _wants_figure(
    slot: QuestionBlueprint,
    affinity: VisualAffinity,
    family: str,
    turn: int,
    focused: bool = False,
) -> bool:
    """The allocation table: the figure goes where it does the most work.

    ``turn`` counts earlier slots of the same topic, difficulty, and kind, so a
    "half of them" rule alternates (the first one gets a figure). ``focused`` marks a
    test on drawing chapters only: there every medium item and half of the easy items
    are figure items too, as in a real chapter test on geometry.
    """
    alternate = turn % 2 == 0
    hard = slot.difficulty in (Difficulty.HARD, Difficulty.VERY_HARD)
    if affinity == VisualAffinity.REQUIRED:
        if hard:
            return True
        if slot.difficulty == Difficulty.MEDIUM:
            return focused or slot.question_type == QuestionKind.ESSAY or alternate
        # Easy items get a figure where reading the figure is the skill itself, and in a
        # geometry test where "cho hình vẽ, tính góc..." is the usual recognition item.
        return (family in READING_FAMILIES or focused) and alternate
    if affinity == VisualAffinity.OPTIONAL:
        return (hard or slot.difficulty == Difficulty.MEDIUM) and alternate
    return False


def figure_role(slot: QuestionBlueprint, family: str) -> VisualRole:
    """A hard plane-geometry essay is a composite exam problem stated in words with a
    supporting figure, a round solid is always stated in words (its drawing has no
    dimensions); every other figure carries data the student reads from it."""
    if family == "round_solid":
        return VisualRole.SCAFFOLD
    if (
        family == "plane_geometry"
        and slot.question_type == QuestionKind.ESSAY
        and slot.difficulty in (Difficulty.HARD, Difficulty.VERY_HARD)
    ):
        return VisualRole.SCAFFOLD
    return VisualRole.DATA


def assign_visual_roles(
    slots: list[QuestionBlueprint],
    subject: str,
    grade: int | None = None,
    chapter: str | None = None,
    teacher_choices: dict[int, bool] | None = None,
) -> list[QuestionBlueprint]:
    """Mark figure-carrying slots per topic, hardest first.

    * A topic taught on a drawing (plane geometry, graphs, tables) gives a figure to
      every hard item, to medium essays and half of medium MCQ/true-false items, and
      to easy items only when reading the figure is the skill.
    * A topic that may use a figure (Oxy, solids, regions) gives one to half of its
      medium and hard items.
    * Every drawing topic keeps at least one figure, on its hardest slot.
    * ``teacher_choices`` (sequence -> wants a figure) overrides the table per slot.
    * A test whose slots are mostly drawing topics (one geometry chapter) gives a figure
      to every hard and medium item and to half of the easy ones.
    * At most ``MAX_FIGURES_PER_ASSIGNMENT`` figures (more for such a focused test, up to
      ``MAX_FIGURES_FOCUSED_ASSIGNMENT``), teacher choices first, then the hardest items.
    """
    if not slots or not is_math_subject(subject):
        return slots
    if grade is not None and grade < MIN_VISUAL_GRADE:
        return slots
    choices = teacher_choices or {}
    drawing_slots = sum(
        1 for slot in slots if _slot_family(slot, chapter)[0] == VisualAffinity.REQUIRED
    )
    focused = drawing_slots >= FOCUSED_DRAWING_SHARE * len(slots)
    limit = (
        min(
            MAX_FIGURES_FOCUSED_ASSIGNMENT,
            max(MAX_FIGURES_PER_ASSIGNMENT, math.ceil(0.7 * drawing_slots)),
        )
        if focused
        else MAX_FIGURES_PER_ASSIGNMENT
    )
    families: dict[int, str] = {}
    forced: list[QuestionBlueprint] = []
    picked: list[QuestionBlueprint] = []
    turns: dict[tuple[str, Difficulty, QuestionKind], int] = {}
    drawing_topics: dict[str, list[QuestionBlueprint]] = {}
    topics_with_figure: set[str] = set()

    for slot in sorted(slots, key=_priority):
        affinity, family = _slot_family(slot, chapter)
        if family is None:
            continue
        families[slot.sequence] = family
        topic = _normalize(slot.topic)
        choice = choices.get(slot.sequence)
        if choice is False:
            continue
        if choice is True:
            forced.append(slot)
            topics_with_figure.add(topic)
            continue
        if affinity == VisualAffinity.REQUIRED:
            drawing_topics.setdefault(topic, []).append(slot)
        key = (topic, slot.difficulty, slot.question_type)
        turn = turns.get(key, 0)
        turns[key] = turn + 1
        if _wants_figure(slot, affinity, family, turn, focused):
            picked.append(slot)
            topics_with_figure.add(topic)

    for topic, topic_slots in drawing_topics.items():
        if topic not in topics_with_figure:
            picked.append(topic_slots[0])  # already sorted hardest first

    ordered = forced + sorted(picked, key=_priority)
    chosen = {slot.sequence for slot in ordered[:limit]}

    return [
        (
            slot.model_copy(
                update={
                    "visual_role": figure_role(slot, families[slot.sequence]),
                    "visual_family": families[slot.sequence],
                    "requires_visual": True,
                }
            )
            if slot.sequence in chosen
            else slot
        )
        for slot in slots
    ]


def _affinity_rank(topic: str, chapter: str | None) -> int:
    probe = QuestionBlueprint(
        sequence=1,
        question_type=QuestionKind.MCQ,
        topic=topic,
        difficulty=Difficulty.EASY,
        score=1,
    )
    affinity, family = _slot_family(probe, chapter)
    if family is None:
        return 2
    return 0 if affinity == VisualAffinity.REQUIRED else 1


def spread_topics(
    topics: list[str],
    kinds: list[QuestionKind],
    difficulties: list[Difficulty],
    subject: str,
    grade: int | None = None,
    chapter: str | None = None,
) -> list[str]:
    """Give each slot a topic so every topic gets a mix of levels and the drawing topics
    get the hardest slot of each round.

    Each topic keeps the number of slots a plain rotation would give it; only which
    slots it gets changes. Without a drawing topic (or with one topic) the plain
    rotation is kept.
    """
    count = len(kinds)
    plain = [topics[index % len(topics)] for index in range(count)]
    if len(topics) < 2 or not is_math_subject(subject):
        return plain
    if grade is not None and grade < MIN_VISUAL_GRADE:
        return plain
    ranks = {topic: _affinity_rank(topic, chapter) for topic in topics}
    if min(ranks.values()) == 2 or len(set(ranks.values())) == 1:
        return plain  # nothing to draw, or every topic is equally drawable
    quota: dict[int, int] = {}
    for index in range(count):
        quota[index % len(topics)] = quota.get(index % len(topics), 0) + 1
    order = sorted(range(len(topics)), key=lambda index: (ranks[topics[index]], index))
    slot_order = sorted(
        range(count),
        key=lambda index: (
            _DIFFICULTY_RANK.get(difficulties[index], 3),
            _KIND_RANK.get(kinds[index], 2),
            index,
        ),
    )
    assigned: list[str] = list(plain)
    cursor = 0
    for slot_index in slot_order:
        for step in range(len(order)):
            topic_index = order[(cursor + step) % len(order)]
            if quota.get(topic_index, 0) > 0:
                quota[topic_index] -= 1
                assigned[slot_index] = topics[topic_index]
                cursor = (cursor + step + 1) % len(order)
                break
    return assigned
