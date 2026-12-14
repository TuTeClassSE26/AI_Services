"""Structured figure descriptions ("figure IR") that the AI fills and generic renderers draw.

A template recognises one wording of one configuration; a description names the parts of the
figure, so any configuration built from those parts is drawn by the same renderer. The AI
reads the question (any wording) and fills one of these models; code checks the numbers
against the question and draws it. Plane constructions keep their step grammar
(``PLANE_GEOMETRY_GUIDE``), which is already a list of steps.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

_NAME_PATTERN = r"^[A-Z](?:'|\d)?'?$"


def _name() -> object:
    """A point name: one capital letter, maybe with a prime or a digit (A, A', A1)."""
    return Field(min_length=1, max_length=3, pattern=_NAME_PATTERN)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Solids of revolution (grade 9 chapter X) ------------------------------------------------


class RoundSegment(_Model):
    """One solid of a stack sharing one vertical axis, listed from top to bottom."""

    kind: Literal["cylinder", "cone", "frustum", "hemisphere", "sphere", "ring"] = (
        Field(
            description=(
                "cylinder: hình trụ; cone: hình nón; frustum: hình nón cụt; hemisphere: nửa hình cầu; "
                "sphere: hình cầu; ring: vành trụ rỗng đứng trong chồng (ống ngắn, bán kính ngoài r, "
                "bán kính trong r2)."
            )
        )
    )
    r: float | None = Field(
        default=None,
        gt=0,
        description="Bán kính đáy (trụ, nón), bán kính cầu, bán kính đáy TRÊN của nón cụt, bán kính ngoài của vành.",
    )
    r2: float | None = Field(
        default=None,
        gt=0,
        description="Bán kính đáy DƯỚI của nón cụt; bán kính trong của vành.",
    )
    h: float | None = Field(
        default=None, gt=0, description="Chiều cao (trụ, nón, nón cụt, vành)."
    )
    l: float | None = Field(  # noqa: E741
        default=None,
        gt=0,
        description="Đường sinh (nón, nón cụt), chỉ để ghi lên hình.",
    )
    apex: Literal["up", "down"] = Field(
        default="up",
        description="Nón: đỉnh hướng lên (up) hay chúc xuống (down). Nửa cầu: vòm lên (up) hay úp xuống (down).",
    )


class RoundCollar(_Model):
    """A strip or a ring wrapped around the wall of one segment, not part of the stack."""

    kind: Literal["band", "ring"] = Field(
        description="band: dải/băng/nhãn mỏng quấn quanh thân; ring: vành dày ôm quanh thân (bán kính ngoài r_out)."
    )
    on: int = Field(
        ge=0,
        le=5,
        description="Số thứ tự (từ 0) của khối trong segments mà nó quấn quanh.",
    )
    from_top: float | None = Field(
        default=None,
        ge=0,
        description="Khoảng cách từ mép trên của khối đó tới mép trên của dải/vành.",
    )
    at_foot: bool = Field(
        default=False,
        description="Dải/vành nằm sát chân (mép dưới) của khối khi không cho from_top.",
    )
    h: float | None = Field(default=None, gt=0, description="Chiều cao của dải/vành.")
    r_out: float | None = Field(
        default=None, gt=0, description="Bán kính ngoài (chỉ với ring)."
    )


class RoundBody(_Model):
    """One object: a stack of solids on one axis, with what is wrapped around it."""

    segments: list[RoundSegment] = Field(min_length=1, max_length=6)
    collars: list[RoundCollar] = Field(default_factory=list, max_length=3)


class RoundFigure(_Model):
    """One or two objects made of round solids."""

    arrangement: Literal["single", "side_by_side", "inside"] = Field(
        default="single",
        description=(
            "single: một vật; side_by_side: hai vật đặt cạnh nhau (ví dụ nung chảy vật 1 đúc thành "
            "vật 2, thêm arrow=true); inside: vật 2 đặt bên trong vật 1, chung trục, chung đáy dưới "
            "(một quả cầu bên trong thì đặt ở giữa)."
        ),
    )
    bodies: list[RoundBody] = Field(min_length=1, max_length=2)
    arrow: bool = Field(
        default=False,
        description="Vẽ mũi tên từ vật 1 sang vật 2 (đúc lại, đổ nước sang).",
    )
    unit: str = Field(default="cm", max_length=4)


# --- Pyramids, prisms (grade 11 chapters IV, VII) ---------------------------------------------


class SolidLength(_Model):
    """A given edge length, written on the edge."""

    edge: str = Field(
        pattern=r"^[A-Z]'?\d?[A-Z]'?\d?$", description="Hai đỉnh, ví dụ AB, SA, AA'."
    )
    value: float = Field(gt=0)


class SolidPoint(_Model):
    """An auxiliary point defined from points already named."""

    name: str = _name()  # type: ignore[assignment]
    kind: Literal[
        "midpoint", "on_segment", "centroid", "center", "foot", "intersection"
    ] = Field(
        description=(
            "midpoint: trung điểm của of=[X,Y]; on_segment: điểm trên đoạn of=[X,Y] với XM/XY = ratio; "
            "centroid: trọng tâm tam giác of=[X,Y,Z]; center: tâm đáy (giao hai đường chéo/tâm đường "
            "tròn ngoại tiếp đáy), of=[]; foot: hình chiếu vuông góc của of[0] lên đường thẳng of[1]of[2] "
            "hoặc mặt phẳng of[1]of[2]of[3]; intersection: giao điểm của đường thẳng of[0]of[1] và of[2]of[3]."
        )
    )
    of: list[str] = Field(default_factory=list, max_length=4)
    ratio: float | None = Field(default=None, gt=0, lt=1)


class SolidFigure(_Model):
    """A pyramid, prism, box or tetrahedron with its auxiliary points."""

    kind: Literal["pyramid", "prism", "box", "cube", "tetrahedron"]
    base: Literal[
        "triangle",
        "right_triangle",
        "isosceles_triangle",
        "equilateral_triangle",
        "square",
        "rectangle",
        "rhombus",
        "parallelogram",
        "trapezoid",
    ] = Field(
        default="triangle",
        description="Hình dạng đáy. Hình hộp chữ nhật: rectangle; lập phương: square; tứ diện: triangle.",
    )
    base_vertices: list[str] = Field(
        min_length=3,
        max_length=4,
        description="Đỉnh đáy theo thứ tự vòng, ví dụ [A,B,C,D].",
    )
    apex: str | None = Field(
        default=None, description="Đỉnh chóp (S), hoặc đỉnh thứ tư của tứ diện (D)."
    )
    top_vertices: list[str] = Field(
        default_factory=list, max_length=4, description="Lăng trụ/hộp: [A',B',C',D']."
    )
    right_at: str | None = Field(
        default=None, description="Đỉnh góc vuông của đáy tam giác vuông/cân."
    )
    apex_over: Literal["vertex", "center", "midpoint", "centroid"] = Field(
        default="center",
        description=(
            "Chân đường cao của chóp: vertex (cạnh bên apex_ref vuông góc đáy, ví dụ SA ⊥ đáy), center "
            "(chóp đều), midpoint (trung điểm cạnh apex_ref, ví dụ mặt bên vuông góc đáy), centroid."
        ),
    )
    apex_ref: str | None = Field(
        default=None, description="Đỉnh (A) hoặc cạnh (AB) ứng với apex_over."
    )
    foot: str | None = Field(
        default=None, description="Tên chân đường cao nếu đề đặt tên (H, O)."
    )
    height: float | None = Field(
        default=None, gt=0, description="Chiều cao chóp/lăng trụ nếu đề cho."
    )
    oblique: bool = Field(default=False, description="Lăng trụ xiên (không đứng).")
    lengths: list[SolidLength] = Field(default_factory=list, max_length=8)
    points: list[SolidPoint] = Field(default_factory=list, max_length=6)
    segments: list[str] = Field(
        default_factory=list,
        max_length=8,
        description="Đoạn phụ cần nối, ví dụ ['SO', 'AH', 'MN'].",
    )
    sections: list[list[str]] = Field(
        default_factory=list,
        max_length=2,
        description="Thiết diện/đa giác cần viền, ví dụ [['M','N','P']].",
    )
    vectors: list[str] = Field(
        default_factory=list,
        max_length=6,
        description="Vectơ cần vẽ mũi tên, ví dụ ['AB', 'AC''].",
    )
    unit: str = Field(default="cm", max_length=4)


# --- Coordinates in the plane (grade 10 chapters IV, VIII) -----------------------------------


class CoordPoint(_Model):
    """CoordPoint."""

    name: str = _name()  # type: ignore[assignment]
    x: float
    y: float


class OxyLine(_Model):
    """The line a·x + b·y + c = 0."""

    name: str = Field(default="d", max_length=6)
    a: float
    b: float
    c: float


class OxyCircle(_Model):
    """Đường tròn."""

    name: str = Field(default="C", max_length=6)
    cx: float
    cy: float
    r: float = Field(gt=0)
    center_name: str | None = Field(default=None, description="Tên tâm nếu đề đặt (I).")


class OxyConic(_Model):
    """A conic in standard position: x²/a² + y²/b² = 1, x²/a² - y²/b² = 1, or y² = 2px."""

    name: str = Field(default="E", max_length=6)
    kind: Literal["ellipse", "hyperbola", "parabola"]
    a: float | None = Field(default=None, gt=0)
    b: float | None = Field(default=None, gt=0)
    p: float | None = Field(default=None, gt=0, description="Parabol y^2 = 2px.")
    foci: bool = Field(default=False, description="Đánh dấu tiêu điểm F1, F2 (hoặc F).")


class OxyFigure(_Model):
    """Points, vectors, lines, circles and conics in Oxy; without axes it is a vector diagram."""

    axes: bool = Field(
        default=True, description="false: hình vectơ trong hình học (không vẽ hệ trục)."
    )
    grid: bool = False
    points: list[CoordPoint] = Field(default_factory=list, max_length=10)
    segments: list[str] = Field(
        default_factory=list, max_length=12, description="['AB', 'BC']"
    )
    vectors: list[str] = Field(
        default_factory=list,
        max_length=8,
        description="Vectơ giữa hai điểm, ['AB', 'AD'].",
    )
    polygons: list[str] = Field(
        default_factory=list, max_length=3, description="Đa giác cần viền, ['ABCD']."
    )
    lines: list[OxyLine] = Field(default_factory=list, max_length=4)
    circles: list[OxyCircle] = Field(default_factory=list, max_length=2)
    conics: list[OxyConic] = Field(default_factory=list, max_length=1)


# --- Coordinates in space (grade 12 chapters II, V) ------------------------------------------


class SpacePoint(_Model):
    """Điểm trong không gian."""

    name: str = _name()  # type: ignore[assignment]
    x: float
    y: float
    z: float


class OxyzSphere(_Model):
    """Mặt cầu."""

    name: str = Field(default="S", max_length=6)
    cx: float
    cy: float
    cz: float
    r: float = Field(gt=0)
    center_name: str = Field(default="I", max_length=3)


class OxyzPlane(_Model):
    """The plane a·x + b·y + c·z + d = 0, drawn as a patch (or its intercept triangle)."""

    name: str = Field(default="P", max_length=6)
    a: float
    b: float
    c: float
    d: float


class OxyzLine(_Model):
    """The line through (x0, y0, z0) with direction (u, v, w)."""

    name: str = Field(default="d", max_length=6)
    x0: float
    y0: float
    z0: float
    u: float
    v: float
    w: float


class OxyzFigure(_Model):
    """Hình trong không gian Oxyz."""

    axes: bool = True
    points: list[SpacePoint] = Field(default_factory=list, max_length=8)
    segments: list[str] = Field(default_factory=list, max_length=10)
    vectors: list[str] = Field(default_factory=list, max_length=6)
    polygons: list[str] = Field(default_factory=list, max_length=2)
    spheres: list[OxyzSphere] = Field(default_factory=list, max_length=1)
    planes: list[OxyzPlane] = Field(default_factory=list, max_length=2)
    lines: list[OxyzLine] = Field(default_factory=list, max_length=2)


# --- Graphs and areas (grade 12 chapter IV) --------------------------------------------------


class GraphFunction(_Model):
    """Một hàm số y = f(x)."""

    name: str = Field(
        default="C", max_length=8, description="Tên đồ thị, ví dụ C, P, f."
    )
    expr: str = Field(
        min_length=1,
        max_length=80,
        description="Biểu thức theo x, ví dụ x^3 - 3x + 1, 2sin(x), e^x, ln(x).",
    )


class GraphShade(_Model):
    """The region between two graphs (or a graph and the x-axis) for from_x ≤ x ≤ to_x."""

    upper: int = Field(ge=0, le=1, description="Số thứ tự đồ thị thứ nhất.")
    lower: int | None = Field(
        default=None, ge=0, le=1, description="Đồ thị thứ hai; bỏ trống = trục hoành."
    )
    from_x: float
    to_x: float


class GraphFigure(_Model):
    """Đồ thị và miền tô."""

    functions: list[GraphFunction] = Field(min_length=1, max_length=2)
    x_min: float | None = None
    x_max: float | None = None
    shade: GraphShade | None = None
    vertical_lines: list[float] = Field(
        default_factory=list, max_length=3, description="Đường thẳng x = a."
    )
    points: list[CoordPoint] = Field(default_factory=list, max_length=4)


# --- Envelope ---------------------------------------------------------------------------------

FigureKind = Literal["round", "solid", "oxy", "oxyz", "graph"]


class FigureIR(_Model):
    """One figure, described by exactly one of the family fields."""

    kind: FigureKind
    round: RoundFigure | None = None
    solid: SolidFigure | None = None
    oxy: OxyFigure | None = None
    oxyz: OxyzFigure | None = None
    graph: GraphFigure | None = None

    def body(
        self,
    ) -> RoundFigure | SolidFigure | OxyFigure | OxyzFigure | GraphFigure | None:
        """The description of ``kind``."""
        return getattr(self, self.kind)


FAMILY_MODELS: dict[FigureKind, type[_Model]] = {
    "round": RoundFigure,
    "solid": SolidFigure,
    "oxy": OxyFigure,
    "oxyz": OxyzFigure,
    "graph": GraphFigure,
}
