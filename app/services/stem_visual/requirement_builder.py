"""Requirement Builder implementing G4 Visual Requirement Construction Gate."""

from __future__ import annotations

from app.schemas.stem_visual import (
    ForbiddenBindingRef,
    LengthConstraint,
    Necessity,
    PointObject,
    ProblemData,
    RequiredElementRef,
    RightAngleConstraint,
    ScaleMode,
    SegmentObject,
    VisualPolicy,
    VisualRequirement,
    VisualType,
)
from app.services.stem_visual_stages import (
    RequirementBuilderProtocol,
    RequirementBuildResult,
)


class DefaultRequirementBuilder(RequirementBuilderProtocol):
    """Builder generating visual rendering rules and forbidden answer leakage constraints."""

    def build_requirement(
        self,
        problem_data: ProblemData,
        policy: VisualPolicy = VisualPolicy.AUTO,
        necessity: Necessity = Necessity.OPTIONAL,
    ) -> RequirementBuildResult:
        """Construct VisualRequirement from validated ProblemData."""
        required_elements: list[RequiredElementRef] = []
        must_not_include: list[ForbiddenBindingRef] = []

        # 1. Collect required geometric object elements (Points, Segments)
        for obj in problem_data.objects:
            if isinstance(obj, PointObject):
                required_elements.append(
                    RequiredElementRef(element_id=obj.id, element_type="point")
                )
            elif isinstance(obj, SegmentObject):
                required_elements.append(
                    RequiredElementRef(element_id=obj.id, element_type="segment")
                )

        # 2. Collect required constraint elements (Right Angle Marker, Given Length Labels)
        for c in problem_data.constraints:
            if isinstance(c, RightAngleConstraint):
                required_elements.append(
                    RequiredElementRef(element_id=c.id, element_type="rightAngleMarker")
                )
            elif isinstance(c, LengthConstraint) and c.source == "given":
                required_elements.append(
                    RequiredElementRef(element_id=c.id, element_type="label")
                )

        # 3. Forbid Unknown Targets from revealing numeric answers in labels
        for u in problem_data.unknowns:
            must_not_include.append(
                ForbiddenBindingRef(
                    target_id=u.target,
                    reason=f"Unknown target '{u.target}' must not include computed numeric answer value in visual spec labels",
                )
            )

        effective_necessity = (
            Necessity.REQUIRED
            if (policy == VisualPolicy.REQUIRED or necessity == Necessity.REQUIRED)
            else Necessity.OPTIONAL
        )

        requirement = VisualRequirement(
            visual_type=VisualType.GEOMETRY_2D,
            necessity=effective_necessity,
            required_elements=tuple(required_elements),
            must_not_include=tuple(must_not_include),
            scale_mode=ScaleMode.ILLUSTRATIVE,
            locale="vi-VN",
        )

        return RequirementBuildResult(
            is_successful=True,
            requirement=requirement,
        )
