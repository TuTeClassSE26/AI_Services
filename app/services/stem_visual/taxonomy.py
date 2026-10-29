"""THPT visual families for coverage reports and capability selection.

These G1–G10 identifiers name drawing families. They are separate from the
pipeline's gate identifiers, which also use G-prefixed numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.schemas.stem_visual import ProblemData


class VisualFamily(StrEnum):
    """Classify high-school math illustrations by drawing family."""

    G1 = "G1"  # Plane geometry
    G2 = "G2"  # Plane relations and transformations
    G3 = "G3"  # Coordinate geometry Oxy
    G4 = "G4"  # Unit circle
    G5 = "G5"  # Function graphs
    G6 = "G6"  # Graph properties
    G7 = "G7"  # Number line and sets
    G8 = "G8"  # Solids
    G9 = "G9"  # Spatial relations
    G10 = "G10"  # Coordinate geometry Oxyz


@dataclass(frozen=True, slots=True)
class FamilyDefinition:
    """Name a visual family and its minimum acceptance-case budget."""

    family: VisualFamily
    name: str
    minimum_cases: int


FAMILIES = (
    FamilyDefinition(VisualFamily.G1, "Hình học phẳng cơ bản", 6),
    FamilyDefinition(VisualFamily.G2, "Quan hệ hình học phẳng", 5),
    FamilyDefinition(VisualFamily.G3, "Hình học tọa độ Oxy", 6),
    FamilyDefinition(VisualFamily.G4, "Đường tròn lượng giác", 4),
    FamilyDefinition(VisualFamily.G5, "Đồ thị hàm số", 8),
    FamilyDefinition(VisualFamily.G6, "Quan hệ và tính chất đồ thị", 7),
    FamilyDefinition(VisualFamily.G7, "Trục số và biểu diễn tập hợp", 4),
    FamilyDefinition(VisualFamily.G8, "Hình học không gian cơ bản", 7),
    FamilyDefinition(VisualFamily.G9, "Quan hệ hình học không gian", 10),
    FamilyDefinition(VisualFamily.G10, "Hình học tọa độ Oxyz", 7),
)


def classify_visual(data: ProblemData) -> tuple[VisualFamily, ...]:
    """Classify an extracted visual by semantic content, allowing overlap."""
    domain = data.domain
    if domain == "math.coordinate_space":
        return (VisualFamily.G10,)
    if domain in (
        "math.spatial_relations",
        "math.tetrahedron_section",
        "math.arbitrary_section",
    ):
        return (VisualFamily.G9, VisualFamily.G8)
    if (
        domain == "math.solid_geometry"
        or domain == "math.round_schematic"
        and (data.schematic_kind in ("cylinder", "cone", "sphere"))
    ):
        return (VisualFamily.G8,)
    if domain == "math.round_schematic" and data.schematic_kind in (
        "unit_circle",
        "unit_circle_construction",
        "unit_circle_variable",
        "unit_circle_variable_no_q",
        "unit_circle_equation_chord",
    ):
        return (VisualFamily.G4,)
    if domain in ("math.function_graph", "math.extended_graph", "math.piecewise_graph"):
        return (VisualFamily.G5, VisualFamily.G6)
    if domain == "math.variation_table":
        return (VisualFamily.G6, VisualFamily.G5)
    if domain in (
        "math.number_line",
        "math.venn",
        "math.venn_cardinality",
        "math.rational_sign",
        "math.sign_table",
    ):
        return (VisualFamily.G7,)
    if domain in (
        "math.coordinate_plane",
        "math.conic",
        "math.transformed_conic",
        "math.line_circle",
        "math.linear_region",
        "math.linear_system",
    ):
        return (VisualFamily.G3,)
    if domain == "math.vector_coordinate":
        return (VisualFamily.G2, VisualFamily.G3)
    if (
        domain == "math.round_schematic"
        and data.schematic_kind == "ferris_wheel_motion"
    ):
        return (VisualFamily.G1, VisualFamily.G5)
    if (
        domain == "math.geometry2d"
        or domain == "math.schematic_geometry"
        or domain == "math.round_schematic"
    ):
        return (VisualFamily.G1,)
    return ()
