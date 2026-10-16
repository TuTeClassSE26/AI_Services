"""Unit tests for Right Triangle Shared Template R2-R5 remediation requirements."""

import pytest
from app.schemas.assignment_generation import QuestionKind, VerificationStatus
from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    SnapshotMcqChoice,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.need_assessor import DefaultNeedAssessor
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from app.services.stem_visual.templates import (
    TemplateMatchStatus,
    normalize_point_id,
    segment_semantic_key,
    triangle_semantic_key,
)
from app.services.stem_visual.templates.right_triangle import (
    parse_right_triangle_evidence,
)


def make_snapshot(stem: str) -> FinalQuestionSnapshot:
    """Helper to create a standard test snapshot."""
    draft = FinalQuestionSnapshot(
        job_id="job_test_right_tri",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=(
            SnapshotMcqChoice(label="A", content="5 cm"),
            SnapshotMcqChoice(label="B", content="6 cm"),
        ),
        correct_labels=("A",),
        final_answer="5 cm",
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="temp",
    )
    correct_hash = compute_canonical_snapshot_hash(draft)
    return FinalQuestionSnapshot(
        job_id="job_test_right_tri",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=(
            SnapshotMcqChoice(label="A", content="5 cm"),
            SnapshotMcqChoice(label="B", content="6 cm"),
        ),
        correct_labels=("A",),
        final_answer="5 cm",
        verification_status=VerificationStatus.PASSED,
        snapshot_hash=correct_hash,
    )


class TestTemplateIdentityHelpers:
    """Tests for typed identity helper invariants."""

    def test_normalize_point_id_valid(self):
        assert normalize_point_id("a") == "A"
        assert normalize_point_id(" B ") == "B"

    def test_normalize_point_id_invalid(self):
        with pytest.raises(ValueError, match="single uppercase letter"):
            normalize_point_id("AB")

        with pytest.raises(ValueError, match="single uppercase letter"):
            normalize_point_id("1")

    def test_segment_semantic_key_valid(self):
        assert segment_semantic_key("A", "B") == ("A", "B")
        assert segment_semantic_key("B", "A") == ("A", "B")

    def test_segment_semantic_key_invalid(self):
        with pytest.raises(ValueError, match="identical endpoints"):
            segment_semantic_key("A", "A")

    def test_triangle_semantic_key_valid(self):
        assert triangle_semantic_key("C", "A", "B") == ("A", "B", "C")

    def test_triangle_semantic_key_invalid(self):
        with pytest.raises(ValueError, match="duplicate vertices"):
            triangle_semantic_key("A", "A", "B")


class TestRightTriangleParserGrammar:
    """Tests for shared parser scoped grammar and rejection criteria."""

    def test_valid_right_triangle_stem(self):
        evidence = parse_right_triangle_evidence(
            "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính độ dài BC."
        )
        assert evidence.match_status == TemplateMatchStatus.SUPPORTED
        assert evidence.right_vertex == "A"
        assert evidence.hypotenuse_name in ("BC", "CB")
        assert len(evidence.evidence_spans) > 0

    @pytest.mark.parametrize(
        "stem",
        [
            "Cho tam giác ABC vuông tại A và B có AB = 3 cm, AC = 4 cm. Tính độ dài BC.",
            "Cho tam giác ABC vuông tại A. Cho tam giác DEF vuông tại D.",
            "Cho tam giác ABC vuông tại A có AB song song AC. Tính BC.",
            "Cho tứ giác ABCD vuông tại A có AB = 3 cm. Tính BC.",
            "Cho tam giác ABC vuông tại A có XAB = 3 cm, AC = 4 cm. Tính BC.",
            "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BCD.",
        ],
    )
    def test_reject_extra_grammar_or_polygons(self, stem: str):
        evidence = parse_right_triangle_evidence(stem)
        assert evidence.match_status in (
            TemplateMatchStatus.UNSUPPORTED,
            TemplateMatchStatus.AMBIGUOUS,
        )

    def test_zero_quantity_returns_invalid(self):
        evidence = parse_right_triangle_evidence(
            "Cho tam giác ABC vuông tại A có AB = 0 cm, AC = 4 cm. Tính BC."
        )
        assert evidence.match_status == TemplateMatchStatus.INVALID

    def test_huge_number_returns_invalid_without_exception(self):
        huge_stem = (
            f"Cho tam giác ABC vuông tại A có AB = {'9' * 400} cm, AC = 4 cm. Tính BC."
        )
        evidence = parse_right_triangle_evidence(huge_stem)
        assert evidence.match_status == TemplateMatchStatus.INVALID

    def test_symbolic_equality_returns_unsupported(self):
        evidence = parse_right_triangle_evidence(
            "Cho tam giác ABC vuông tại A có AB = AC. Tính BC."
        )
        assert evidence.match_status == TemplateMatchStatus.UNSUPPORTED

    def test_degenerate_segment_returns_invalid_without_exception(self):
        evidence = parse_right_triangle_evidence(
            "Cho tam giác ABC vuông tại A có AA = 3 cm, AC = 4 cm. Tính BC."
        )
        assert evidence.match_status == TemplateMatchStatus.INVALID
        assert evidence.detail_code == "INVALID_GEOMETRY_SPECIFICATION"


class TestNeedAssessorMapping:
    """Tests for match status mapping in Need Assessor."""

    def test_unsupported_returns_unsupported_status(self):
        assessor = DefaultNeedAssessor()
        snapshot = make_snapshot(
            "Cho tam giác ABC vuông tại A và B có AB = 3 cm. Tính BC."
        )
        res = assessor.assess_need(snapshot, policy=VisualPolicy.REQUIRED)
        assert res.status == VisualStatus.UNSUPPORTED

    def test_invalid_returns_failed_status(self):
        assessor = DefaultNeedAssessor()
        snapshot = make_snapshot(
            "Cho tam giác ABC vuông tại A có AB = 0 cm, AC = 4 cm. Tính BC."
        )
        res = assessor.assess_need(snapshot, policy=VisualPolicy.REQUIRED)
        assert res.status == VisualStatus.FAILED
        assert res.detail_code == "INVALID_GIVEN_QUANTITY"

    def test_non_visual_auto_returns_not_required(self):
        assessor = DefaultNeedAssessor()
        snapshot = make_snapshot("Giải phương trình x + 5 = 10.")
        res = assessor.assess_need(snapshot, policy=VisualPolicy.AUTO)
        assert res.status == VisualStatus.NOT_REQUIRED
        assert res.detail_code == "VISUAL_NOT_REQUIRED"


class TestQuantityParserAndImmutability:
    """Tests for quantity parser strictness and DTO immutability."""

    def test_parse_quantity_with_unit_strictness(self):
        from app.services.stem_visual.spec_validator import parse_quantity_with_unit

        assert parse_quantity_with_unit("-3 cm") is None
        assert parse_quantity_with_unit("3 cm, 999 cm") is None
        assert parse_quantity_with_unit("3 km") is None
        assert parse_quantity_with_unit(" 4.5  cm ") == (4.5, "cm")

    def test_dto_frozen_immutability(self):
        from app.schemas.stem_visual import LengthConstraint, ProblemData

        data = ProblemData(
            problem_version=1,
            constraints=(
                LengthConstraint(
                    id="c1", target="AB", value=3.0, unit="cm", source="given"
                ),
            ),
        )

        with pytest.raises((TypeError, Exception)):
            data.problem_version = 999  # type: ignore[misc]


class TestG3G5RemediationValidation:
    """Targeted tests for G3/G5 topology, inventory, and Unicode digit leakage."""

    def test_g3_rejects_segment_endpoint_topology_mismatch(self):
        from app.schemas.stem_visual import (
            LengthConstraint,
            PointObject,
            ProblemData,
            ProblemUnknown,
            RightAngleConstraint,
            SegmentObject,
            TriangleObject,
        )
        from app.services.stem_visual.problem_validator import DefaultProblemValidator

        validator = DefaultProblemValidator()
        snapshot = make_snapshot(
            "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC."
        )

        # Candidate with segment AB having incorrect endpoints B-C
        candidate = ProblemData(
            problem_version=1,
            objects=(
                PointObject(id="A"),
                PointObject(id="B"),
                PointObject(id="C"),
                SegmentObject(id="AB", endpoints=("B", "C")),  # Mismatch!
                SegmentObject(id="AC", endpoints=("A", "C")),
                SegmentObject(id="BC", endpoints=("B", "C")),
                TriangleObject(id="ABC", vertices=("A", "B", "C")),
            ),
            constraints=(
                LengthConstraint(
                    id="c1", target="AB", value=3.0, unit="cm", source="given"
                ),
                LengthConstraint(
                    id="c2", target="AC", value=4.0, unit="cm", source="given"
                ),
                RightAngleConstraint(id="c3", vertex="A", arms=("AB", "AC")),
            ),
            unknowns=(ProblemUnknown(target="BC", quantity="length"),),
        )

        res = validator.validate_problem(snapshot, candidate)
        assert res.is_valid is False
        assert any("topology mismatch" in f for f in res.findings)

    def test_g5_rejects_unicode_digit_leakage_in_unknown(self):
        from app.schemas.stem_visual import (
            LengthConstraint,
            PointElement,
            PointObject,
            ProblemData,
            ProblemUnknown,
            RightAngleConstraint,
            RightAngleMarkerElement,
            SegmentElement,
            SegmentObject,
            TriangleObject,
            ViewportLayout,
            VisualRequirement,
            VisualSpec,
        )
        from app.services.stem_visual.spec_validator import DefaultSpecValidator

        validator = DefaultSpecValidator()

        data = ProblemData(
            problem_version=1,
            objects=(
                PointObject(id="A"),
                PointObject(id="B"),
                PointObject(id="C"),
                SegmentObject(id="AB", endpoints=("A", "B")),
                SegmentObject(id="AC", endpoints=("A", "C")),
                SegmentObject(id="BC", endpoints=("B", "C")),
                TriangleObject(id="ABC", vertices=("A", "B", "C")),
            ),
            constraints=(
                LengthConstraint(
                    id="c1", target="AB", value=3.0, unit="cm", source="given"
                ),
                LengthConstraint(
                    id="c2", target="AC", value=4.0, unit="cm", source="given"
                ),
                RightAngleConstraint(id="c3", vertex="A", arms=("AB", "AC")),
            ),
            unknowns=(ProblemUnknown(target="BC", quantity="length"),),
        )

        req = VisualRequirement()

        # Spec with Unicode digit '٥' (Arabic-Indic 5) in unknown segment BC label
        spec = VisualSpec(
            problem_version=1,
            elements=(
                PointElement(id="p_A", x=150, y=480, label="A", bindings=("A",)),
                PointElement(id="p_B", x=150, y=180, label="B", bindings=("B",)),
                PointElement(id="p_C", x=550, y=480, label="C", bindings=("C",)),
                SegmentElement(
                    id="s_AB",
                    from_point="p_A",
                    to_point="p_B",
                    label="3 cm",
                    bindings=("AB", "c1"),
                ),
                SegmentElement(
                    id="s_AC",
                    from_point="p_A",
                    to_point="p_C",
                    label="4 cm",
                    bindings=("AC", "c2"),
                ),
                SegmentElement(
                    id="s_BC",
                    from_point="p_B",
                    to_point="p_C",
                    label="٥ cm",
                    bindings=("BC",),
                ),  # Unicode digit!
                RightAngleMarkerElement(
                    id="ram_c3",
                    vertex="p_A",
                    arm1="s_AB",
                    arm2="s_AC",
                    bindings=("c3",),
                ),
            ),
            layout=ViewportLayout(width=800, height=600),
        )

        res = validator.validate_spec(spec, data, req)
        assert res.is_valid is False
        assert any("exposes numeric answer value" in f for f in res.findings)

    def test_g5_rejects_invalid_point_label_and_bindings_mutations(self):
        from app.schemas.stem_visual import (
            LengthConstraint,
            PointElement,
            PointObject,
            ProblemData,
            ProblemUnknown,
            RightAngleConstraint,
            RightAngleMarkerElement,
            SegmentElement,
            SegmentObject,
            TriangleObject,
            ViewportLayout,
            VisualRequirement,
            VisualSpec,
        )
        from app.services.stem_visual.spec_validator import DefaultSpecValidator

        validator = DefaultSpecValidator()
        data = ProblemData(
            problem_version=1,
            objects=(
                PointObject(id="A"),
                PointObject(id="B"),
                PointObject(id="C"),
                SegmentObject(id="AB", endpoints=("A", "B")),
                SegmentObject(id="AC", endpoints=("A", "C")),
                SegmentObject(id="BC", endpoints=("B", "C")),
                TriangleObject(id="ABC", vertices=("A", "B", "C")),
            ),
            constraints=(
                LengthConstraint(
                    id="c1", target="AB", value=3.0, unit="cm", source="given"
                ),
                LengthConstraint(
                    id="c2", target="AC", value=4.0, unit="cm", source="given"
                ),
                RightAngleConstraint(id="c3", vertex="A", arms=("AB", "AC")),
            ),
            unknowns=(ProblemUnknown(target="BC", quantity="length"),),
        )
        req = VisualRequirement()

        # Mutation 1: Point A has label 'BC = 5 cm'
        spec1 = VisualSpec(
            problem_version=1,
            elements=(
                PointElement(
                    id="p_A", x=150, y=480, label="BC = 5 cm", bindings=("A",)
                ),
                PointElement(id="p_B", x=150, y=180, label="B", bindings=("B",)),
                PointElement(id="p_C", x=550, y=480, label="C", bindings=("C",)),
                SegmentElement(
                    id="s_AB",
                    from_point="p_A",
                    to_point="p_B",
                    label="3 cm",
                    bindings=("AB", "c1"),
                ),
                SegmentElement(
                    id="s_AC",
                    from_point="p_A",
                    to_point="p_C",
                    label="4 cm",
                    bindings=("AC", "c2"),
                ),
                SegmentElement(
                    id="s_BC",
                    from_point="p_B",
                    to_point="p_C",
                    label="?",
                    bindings=("BC",),
                ),
                RightAngleMarkerElement(
                    id="ram_c3",
                    vertex="p_A",
                    arm1="s_AB",
                    arm2="s_AC",
                    bindings=("c3",),
                ),
            ),
            layout=ViewportLayout(width=800, height=600),
        )
        res1 = validator.validate_spec(spec1, data, req)
        assert res1.is_valid is False
        assert any("point label must match point name" in f for f in res1.findings)

        # Mutation 2: Unknown BC has label 'five cm'
        spec2 = VisualSpec(
            problem_version=1,
            elements=(
                PointElement(id="p_A", x=150, y=480, label="A", bindings=("A",)),
                PointElement(id="p_B", x=150, y=180, label="B", bindings=("B",)),
                PointElement(id="p_C", x=550, y=480, label="C", bindings=("C",)),
                SegmentElement(
                    id="s_AB",
                    from_point="p_A",
                    to_point="p_B",
                    label="3 cm",
                    bindings=("AB", "c1"),
                ),
                SegmentElement(
                    id="s_AC",
                    from_point="p_A",
                    to_point="p_C",
                    label="4 cm",
                    bindings=("AC", "c2"),
                ),
                SegmentElement(
                    id="s_BC",
                    from_point="p_B",
                    to_point="p_C",
                    label="five cm",
                    bindings=("BC",),
                ),
                RightAngleMarkerElement(
                    id="ram_c3",
                    vertex="p_A",
                    arm1="s_AB",
                    arm2="s_AC",
                    bindings=("c3",),
                ),
            ),
            layout=ViewportLayout(width=800, height=600),
        )
        res2 = validator.validate_spec(spec2, data, req)
        assert res2.is_valid is False

        # Mutation 3: Point A has no bindings
        spec3 = VisualSpec(
            problem_version=1,
            elements=(
                PointElement(id="p_A", x=150, y=480, label="A", bindings=()),
                PointElement(id="p_B", x=150, y=180, label="B", bindings=("B",)),
                PointElement(id="p_C", x=550, y=480, label="C", bindings=("C",)),
                SegmentElement(
                    id="s_AB",
                    from_point="p_A",
                    to_point="p_B",
                    label="3 cm",
                    bindings=("AB", "c1"),
                ),
                SegmentElement(
                    id="s_AC",
                    from_point="p_A",
                    to_point="p_C",
                    label="4 cm",
                    bindings=("AC", "c2"),
                ),
                SegmentElement(
                    id="s_BC",
                    from_point="p_B",
                    to_point="p_C",
                    label="?",
                    bindings=("BC",),
                ),
                RightAngleMarkerElement(
                    id="ram_c3",
                    vertex="p_A",
                    arm1="s_AB",
                    arm2="s_AC",
                    bindings=("c3",),
                ),
            ),
            layout=ViewportLayout(width=800, height=600),
        )
        res3 = validator.validate_spec(spec3, data, req)
        assert res3.is_valid is False
        assert any("bindings invalid" in f for f in res3.findings)

        # Mutation 4: Point A has multiple bindings ('A', 'B')
        spec4 = VisualSpec(
            problem_version=1,
            elements=(
                PointElement(id="p_A", x=150, y=480, label="A", bindings=("A", "B")),
                PointElement(id="p_B", x=150, y=180, label="B", bindings=("B",)),
                PointElement(id="p_C", x=550, y=480, label="C", bindings=("C",)),
                SegmentElement(
                    id="s_AB",
                    from_point="p_A",
                    to_point="p_B",
                    label="3 cm",
                    bindings=("AB", "c1"),
                ),
                SegmentElement(
                    id="s_AC",
                    from_point="p_A",
                    to_point="p_C",
                    label="4 cm",
                    bindings=("AC", "c2"),
                ),
                SegmentElement(
                    id="s_BC",
                    from_point="p_B",
                    to_point="p_C",
                    label="?",
                    bindings=("BC",),
                ),
                RightAngleMarkerElement(
                    id="ram_c3",
                    vertex="p_A",
                    arm1="s_AB",
                    arm2="s_AC",
                    bindings=("c3",),
                ),
            ),
            layout=ViewportLayout(width=800, height=600),
        )
        res4 = validator.validate_spec(spec4, data, req)
        assert res4.is_valid is False
        assert any("bindings invalid" in f for f in res4.findings)

    def test_g3_rejects_duplicate_right_angle_arms(self):
        from app.schemas.stem_visual import (
            LengthConstraint,
            PointObject,
            ProblemData,
            ProblemUnknown,
            RightAngleConstraint,
            SegmentObject,
            TriangleObject,
        )
        from app.services.stem_visual.problem_validator import DefaultProblemValidator

        validator = DefaultProblemValidator()
        snapshot = make_snapshot(
            "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC."
        )

        data = ProblemData(
            problem_version=1,
            objects=(
                PointObject(id="A"),
                PointObject(id="B"),
                PointObject(id="C"),
                SegmentObject(id="AB", endpoints=("A", "B")),
                SegmentObject(id="AC", endpoints=("A", "C")),
                SegmentObject(id="BC", endpoints=("B", "C")),
                TriangleObject(id="ABC", vertices=("A", "B", "C")),
            ),
            constraints=(
                LengthConstraint(
                    id="c1", target="AB", value=3.0, unit="cm", source="given"
                ),
                LengthConstraint(
                    id="c2", target="AC", value=4.0, unit="cm", source="given"
                ),
                RightAngleConstraint(
                    id="c3", vertex="A", arms=("AB", "AB")
                ),  # Duplicate arms!
            ),
            unknowns=(ProblemUnknown(target="BC", quantity="length"),),
        )

        res = validator.validate_problem(snapshot, data)
        assert res.is_valid is False
        assert any("arms must be distinct" in f for f in res.findings)

    def test_g5_rejects_scale_mode_mismatch(self):
        from app.schemas.stem_visual import (
            LengthConstraint,
            PointElement,
            PointObject,
            ProblemData,
            ProblemUnknown,
            RightAngleConstraint,
            RightAngleMarkerElement,
            ScaleMode,
            SegmentElement,
            SegmentObject,
            TriangleObject,
            ViewportLayout,
            VisualRequirement,
            VisualSpec,
        )
        from app.services.stem_visual.spec_validator import DefaultSpecValidator

        validator = DefaultSpecValidator()
        data = ProblemData(
            problem_version=1,
            objects=(
                PointObject(id="A"),
                PointObject(id="B"),
                PointObject(id="C"),
                SegmentObject(id="AB", endpoints=("A", "B")),
                SegmentObject(id="AC", endpoints=("A", "C")),
                SegmentObject(id="BC", endpoints=("B", "C")),
                TriangleObject(id="ABC", vertices=("A", "B", "C")),
            ),
            constraints=(
                LengthConstraint(
                    id="c1", target="AB", value=3.0, unit="cm", source="given"
                ),
                LengthConstraint(
                    id="c2", target="AC", value=4.0, unit="cm", source="given"
                ),
                RightAngleConstraint(id="c3", vertex="A", arms=("AB", "AC")),
            ),
            unknowns=(ProblemUnknown(target="BC", quantity="length"),),
        )
        req = VisualRequirement(scale_mode=ScaleMode.ILLUSTRATIVE)

        spec = VisualSpec(
            problem_version=1,
            scale_mode=ScaleMode.EXACT,  # Mismatch!
            elements=(
                PointElement(id="p_A", x=150, y=480, label="A", bindings=("A",)),
                PointElement(id="p_B", x=150, y=180, label="B", bindings=("B",)),
                PointElement(id="p_C", x=550, y=480, label="C", bindings=("C",)),
                SegmentElement(
                    id="s_AB",
                    from_point="p_A",
                    to_point="p_B",
                    label="3 cm",
                    bindings=("AB", "c1"),
                ),
                SegmentElement(
                    id="s_AC",
                    from_point="p_A",
                    to_point="p_C",
                    label="4 cm",
                    bindings=("AC", "c2"),
                ),
                SegmentElement(
                    id="s_BC",
                    from_point="p_B",
                    to_point="p_C",
                    label="?",
                    bindings=("BC",),
                ),
                RightAngleMarkerElement(
                    id="ram_c3",
                    vertex="p_A",
                    arm1="s_AB",
                    arm2="s_AC",
                    bindings=("c3",),
                ),
            ),
            layout=ViewportLayout(width=800, height=600),
        )

        res = validator.validate_spec(spec, data, req)
        assert res.is_valid is False
        assert any("scale_mode" in f for f in res.findings)

    def test_g5_rejects_segment_endpoints_topology_mismatch_with_bound_object(self):
        """P1: Changing endpoints of s_BC to A-B while keeping binding 'BC' must fail G5."""
        from app.schemas.stem_visual import (
            LengthConstraint,
            PointElement,
            PointObject,
            ProblemData,
            ProblemUnknown,
            RightAngleConstraint,
            RightAngleMarkerElement,
            SegmentElement,
            SegmentObject,
            TriangleObject,
            ViewportLayout,
            VisualRequirement,
            VisualSpec,
        )
        from app.services.stem_visual.spec_validator import DefaultSpecValidator

        validator = DefaultSpecValidator()
        data = ProblemData(
            problem_version=1,
            objects=(
                PointObject(id="A"),
                PointObject(id="B"),
                PointObject(id="C"),
                SegmentObject(id="AB", endpoints=("A", "B")),
                SegmentObject(id="AC", endpoints=("A", "C")),
                SegmentObject(id="BC", endpoints=("B", "C")),
                TriangleObject(id="ABC", vertices=("A", "B", "C")),
            ),
            constraints=(
                LengthConstraint(
                    id="c1", target="AB", value=3.0, unit="cm", source="given"
                ),
                LengthConstraint(
                    id="c2", target="AC", value=4.0, unit="cm", source="given"
                ),
                RightAngleConstraint(id="c3", vertex="A", arms=("AB", "AC")),
            ),
            unknowns=(ProblemUnknown(target="BC", quantity="length"),),
        )
        req = VisualRequirement()

        # s_BC endpoints set to p_A and p_B instead of p_B and p_C!
        spec = VisualSpec(
            problem_version=1,
            elements=(
                PointElement(id="p_A", x=150, y=480, label="A", bindings=("A",)),
                PointElement(id="p_B", x=150, y=180, label="B", bindings=("B",)),
                PointElement(id="p_C", x=550, y=480, label="C", bindings=("C",)),
                SegmentElement(
                    id="s_AB",
                    from_point="p_A",
                    to_point="p_B",
                    label="3 cm",
                    bindings=("AB", "c1"),
                ),
                SegmentElement(
                    id="s_AC",
                    from_point="p_A",
                    to_point="p_C",
                    label="4 cm",
                    bindings=("AC", "c2"),
                ),
                SegmentElement(
                    id="s_BC",
                    from_point="p_A",
                    to_point="p_B",
                    label="?",
                    bindings=("BC",),
                ),  # Endpoints mismatch!
                RightAngleMarkerElement(
                    id="ram_c3",
                    vertex="p_A",
                    arm1="s_AB",
                    arm2="s_AC",
                    bindings=("c3",),
                ),
            ),
            layout=ViewportLayout(width=800, height=600),
        )

        res = validator.validate_spec(spec, data, req)
        assert res.is_valid is False
        assert any("topology mismatch" in f or "bijection" in f for f in res.findings)

    def test_g3_rejects_non_length_unknown_quantity(self):
        """P2: Unknown target with quantity='area' must fail G3."""
        from app.schemas.stem_visual import (
            LengthConstraint,
            PointObject,
            ProblemData,
            ProblemUnknown,
            RightAngleConstraint,
            SegmentObject,
            TriangleObject,
        )
        from app.services.stem_visual.problem_validator import DefaultProblemValidator

        from tests.unit.services.stem_visual.test_right_triangle_template import (
            make_snapshot,
        )

        validator = DefaultProblemValidator()
        snapshot = make_snapshot(
            "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính diện tích ABC."
        )

        data = ProblemData(
            problem_version=1,
            objects=(
                PointObject(id="A"),
                PointObject(id="B"),
                PointObject(id="C"),
                SegmentObject(id="AB", endpoints=("A", "B")),
                SegmentObject(id="AC", endpoints=("A", "C")),
                SegmentObject(id="BC", endpoints=("B", "C")),
                TriangleObject(id="ABC", vertices=("A", "B", "C")),
            ),
            constraints=(
                LengthConstraint(
                    id="c1", target="AB", value=3.0, unit="cm", source="given"
                ),
                LengthConstraint(
                    id="c2", target="AC", value=4.0, unit="cm", source="given"
                ),
                RightAngleConstraint(id="c3", vertex="A", arms=("AB", "AC")),
            ),
            unknowns=(
                ProblemUnknown(target="BC", quantity="area"),
            ),  # Non-length quantity!
        )

        res = validator.validate_problem(snapshot, data)
        assert res.is_valid is False
        assert any("quantity invalid" in f for f in res.findings)

    def test_g5_rejects_unrecognized_binding_reference(self):
        """P2: Binding ('BC', 'missing') must fail G5."""
        from app.schemas.stem_visual import (
            LengthConstraint,
            PointElement,
            PointObject,
            ProblemData,
            ProblemUnknown,
            RightAngleConstraint,
            RightAngleMarkerElement,
            SegmentElement,
            SegmentObject,
            TriangleObject,
            ViewportLayout,
            VisualRequirement,
            VisualSpec,
        )
        from app.services.stem_visual.spec_validator import DefaultSpecValidator

        validator = DefaultSpecValidator()
        data = ProblemData(
            problem_version=1,
            objects=(
                PointObject(id="A"),
                PointObject(id="B"),
                PointObject(id="C"),
                SegmentObject(id="AB", endpoints=("A", "B")),
                SegmentObject(id="AC", endpoints=("A", "C")),
                SegmentObject(id="BC", endpoints=("B", "C")),
                TriangleObject(id="ABC", vertices=("A", "B", "C")),
            ),
            constraints=(
                LengthConstraint(
                    id="c1", target="AB", value=3.0, unit="cm", source="given"
                ),
                LengthConstraint(
                    id="c2", target="AC", value=4.0, unit="cm", source="given"
                ),
                RightAngleConstraint(id="c3", vertex="A", arms=("AB", "AC")),
            ),
            unknowns=(ProblemUnknown(target="BC", quantity="length"),),
        )
        req = VisualRequirement()

        spec = VisualSpec(
            problem_version=1,
            elements=(
                PointElement(id="p_A", x=150, y=480, label="A", bindings=("A",)),
                PointElement(id="p_B", x=150, y=180, label="B", bindings=("B",)),
                PointElement(id="p_C", x=550, y=480, label="C", bindings=("C",)),
                SegmentElement(
                    id="s_AB",
                    from_point="p_A",
                    to_point="p_B",
                    label="3 cm",
                    bindings=("AB", "c1"),
                ),
                SegmentElement(
                    id="s_AC",
                    from_point="p_A",
                    to_point="p_C",
                    label="4 cm",
                    bindings=("AC", "c2"),
                ),
                SegmentElement(
                    id="s_BC",
                    from_point="p_B",
                    to_point="p_C",
                    label="?",
                    bindings=("BC", "missing"),
                ),  # Nonexistent binding!
                RightAngleMarkerElement(
                    id="ram_c3",
                    vertex="p_A",
                    arm1="s_AB",
                    arm2="s_AC",
                    bindings=("c3",),
                ),
            ),
            layout=ViewportLayout(width=800, height=600),
        )

        res = validator.validate_spec(spec, data, req)
        assert res.is_valid is False
        assert any(
            "unrecognized or nonexistent binding reference" in f for f in res.findings
        )


@pytest.mark.asyncio
class TestPipelineWithRightTriangleVariants:
    """Integration test suite covering G3-G5 remediation counterexamples."""

    async def test_right_triangle_at_vertex_b(self):
        """Verify pipeline handles right triangle at vertex B correctly in G5 marker generation."""
        pipeline = StemVisualPipeline()
        snapshot = make_snapshot(
            "Cho tam giác ABC vuông tại B có AB = 3 cm, BC = 4 cm. Tính AC."
        )
        result = await pipeline.run_pipeline(snapshot, policy=VisualPolicy.REQUIRED)
        assert result.is_successful is True
        assert result.status == VisualStatus.SPEC_GENERATED
        spec = result.spec
        assert spec is not None
        # Check marker element
        marker = next(
            (
                e
                for e in spec.elements
                if getattr(e, "type", None) == "rightAngleMarker"
            ),
            None,
        )
        assert marker is not None
        assert marker.vertex == "p_B"
        assert marker.arm1 in ("s_AB", "s_BA")
        assert marker.arm2 in ("s_BC", "s_CB")

    async def test_pipeline_rejects_zero_quantity_with_failed_status(self):
        pipeline = StemVisualPipeline()
        snapshot = make_snapshot(
            "Cho tam giác ABC vuông tại A có AB = 0 cm, AC = 4 cm. Tính BC."
        )
        result = await pipeline.run_pipeline(snapshot, policy=VisualPolicy.REQUIRED)
        assert result.is_successful is False
        assert result.status == VisualStatus.FAILED
        assert result.detail_code == "INVALID_GIVEN_QUANTITY"

    async def test_pipeline_rejects_huge_number_with_failed_status(self):
        pipeline = StemVisualPipeline()
        snapshot = make_snapshot(
            f"Cho tam giác ABC vuông tại A có AB = {'9' * 400} cm, AC = 4 cm. Tính BC."
        )
        result = await pipeline.run_pipeline(snapshot, policy=VisualPolicy.REQUIRED)
        assert result.is_successful is False
        assert result.status == VisualStatus.FAILED
        assert result.detail_code == "INVALID_GIVEN_QUANTITY"

    async def test_pipeline_renamed_vertices_xyz(self):
        """SV01: Pipeline correctly handles renamed triangle XYZ at vertex Y."""
        pipeline = StemVisualPipeline()
        snapshot = make_snapshot(
            "Cho tam giác XYZ vuông tại Y có XY = 3 cm, YZ = 4 cm. Tính XZ."
        )
        result = await pipeline.run_pipeline(snapshot, policy=VisualPolicy.REQUIRED)
        assert result.is_successful is True
        assert result.status == VisualStatus.SPEC_GENERATED
        assert result.spec is not None
        pts = {
            e.id for e in result.spec.elements if getattr(e, "type", None) == "point"
        }
        assert pts == {"p_X", "p_Y", "p_Z"}
        marker = next(
            (
                e
                for e in result.spec.elements
                if getattr(e, "type", None) == "rightAngleMarker"
            ),
            None,
        )
        assert marker is not None
        assert marker.vertex == "p_Y"

    async def test_pipeline_decimal_comma_and_units(self):
        """SV03: Pipeline handles decimal comma and unit mm."""
        pipeline = StemVisualPipeline()
        snapshot = make_snapshot(
            "Cho tam giác DEF vuông tại D có DE = 3,5 mm, DF = 4,5 mm. Tính EF."
        )
        result = await pipeline.run_pipeline(snapshot, policy=VisualPolicy.REQUIRED)
        assert result.is_successful is True
        assert result.status == VisualStatus.SPEC_GENERATED
        assert result.spec is not None

    async def test_pipeline_g1_failure_untrusted_necessity_is_none(self):
        """P3: Untrusted snapshot G1 failure under AUTO returns necessity=None."""
        from app.schemas.assignment_generation import QuestionKind, VerificationStatus
        from app.schemas.stem_visual import (
            FinalQuestionSnapshot,
            VisualPolicy,
            VisualStatus,
        )

        pipeline = StemVisualPipeline()
        bad_snapshot = FinalQuestionSnapshot(
            job_id="job_bad_hash",
            sequence=1,
            question_version=1,
            question_type=QuestionKind.MCQ,
            stem="Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC.",
            verification_status=VerificationStatus.PASSED,
            snapshot_hash="invalid_mismatched_hash",
        )
        res = await pipeline.run_pipeline(bad_snapshot, policy=VisualPolicy.AUTO)
        assert res.is_successful is False
        assert res.status == VisualStatus.BLOCKED_BY_QUESTION
        assert res.necessity is None
        assert res.is_required is None


class TestPipelineConfigValidation:
    """Sync tests for pipeline configuration boundary validation."""

    def test_pipeline_rejects_invalid_max_spec_repairs_config(self):
        """P4: Config boundaries for max_spec_repairs must be in range 0..2."""
        with pytest.raises(ValueError, match="max_spec_repairs config invalid"):
            StemVisualPipeline(max_spec_repairs=-1)

        with pytest.raises(ValueError, match="max_spec_repairs config invalid"):
            StemVisualPipeline(max_spec_repairs=3)

        with pytest.raises(ValueError, match="max_spec_repairs config invalid"):
            StemVisualPipeline(max_spec_repairs=True)  # type: ignore[arg-type]


class TestRemediationGapsClosed:
    """Explicit tests proving SVERR-001, SVERR-002, SVERR-003, and SVERR-004 are permanently resolved."""

    def test_sverr_001_c07_extra_bindings_rejected(self):
        """SVERR-001 (C07): Segment with extra bindings (BC, A, ABC) is strictly rejected."""
        from app.schemas.stem_visual import (
            LengthConstraint,
            PointElement,
            PointObject,
            ProblemData,
            ProblemUnknown,
            RightAngleConstraint,
            RightAngleMarkerElement,
            SegmentElement,
            SegmentObject,
            TriangleObject,
            ViewportLayout,
            VisualRequirement,
            VisualSpec,
        )
        from app.services.stem_visual.spec_validator import DefaultSpecValidator

        validator = DefaultSpecValidator()
        data = ProblemData(
            problem_version=1,
            objects=(
                PointObject(id="A"),
                PointObject(id="B"),
                PointObject(id="C"),
                SegmentObject(id="AB", endpoints=("A", "B")),
                SegmentObject(id="AC", endpoints=("A", "C")),
                SegmentObject(id="BC", endpoints=("B", "C")),
                TriangleObject(id="ABC", vertices=("A", "B", "C")),
            ),
            constraints=(
                LengthConstraint(
                    id="c1", target="AB", value=3.0, unit="cm", source="given"
                ),
                LengthConstraint(
                    id="c2", target="AC", value=4.0, unit="cm", source="given"
                ),
                RightAngleConstraint(id="c3", vertex="A", arms=("AB", "AC")),
            ),
            unknowns=(ProblemUnknown(target="BC", quantity="length"),),
        )
        req = VisualRequirement()

        # s_BC given extra bindings ('BC', 'A', 'ABC')
        spec = VisualSpec(
            problem_version=1,
            elements=(
                PointElement(id="p_A", x=150, y=480, label="A", bindings=("A",)),
                PointElement(id="p_B", x=150, y=180, label="B", bindings=("B",)),
                PointElement(id="p_C", x=550, y=480, label="C", bindings=("C",)),
                SegmentElement(
                    id="s_AB",
                    from_point="p_A",
                    to_point="p_B",
                    label="3 cm",
                    bindings=("AB", "c1"),
                ),
                SegmentElement(
                    id="s_AC",
                    from_point="p_A",
                    to_point="p_C",
                    label="4 cm",
                    bindings=("AC", "c2"),
                ),
                SegmentElement(
                    id="s_BC",
                    from_point="p_B",
                    to_point="p_C",
                    label="?",
                    bindings=("BC", "A", "ABC"),
                ),
                RightAngleMarkerElement(
                    id="ram_c3",
                    vertex="p_A",
                    arm1="s_AB",
                    arm2="s_AC",
                    bindings=("c3",),
                ),
            ),
            layout=ViewportLayout(width=800, height=600),
        )
        res = validator.validate_spec(spec, data, req)
        assert res.is_valid is False
        assert any(
            "must have exactly 1 binding matching segment ID" in f for f in res.findings
        )

    def test_sverr_004_c09_unknown_label_none_rejected(self):
        """SVERR-004 (C09): Unknown target segment with label=None is strictly rejected."""
        from app.schemas.stem_visual import (
            LengthConstraint,
            PointElement,
            PointObject,
            ProblemData,
            ProblemUnknown,
            RightAngleConstraint,
            RightAngleMarkerElement,
            SegmentElement,
            SegmentObject,
            TriangleObject,
            ViewportLayout,
            VisualRequirement,
            VisualSpec,
        )
        from app.services.stem_visual.spec_validator import DefaultSpecValidator

        validator = DefaultSpecValidator()
        data = ProblemData(
            problem_version=1,
            objects=(
                PointObject(id="A"),
                PointObject(id="B"),
                PointObject(id="C"),
                SegmentObject(id="AB", endpoints=("A", "B")),
                SegmentObject(id="AC", endpoints=("A", "C")),
                SegmentObject(id="BC", endpoints=("B", "C")),
                TriangleObject(id="ABC", vertices=("A", "B", "C")),
            ),
            constraints=(
                LengthConstraint(
                    id="c1", target="AB", value=3.0, unit="cm", source="given"
                ),
                LengthConstraint(
                    id="c2", target="AC", value=4.0, unit="cm", source="given"
                ),
                RightAngleConstraint(id="c3", vertex="A", arms=("AB", "AC")),
            ),
            unknowns=(ProblemUnknown(target="BC", quantity="length"),),
        )
        req = VisualRequirement()

        # s_BC has label=None
        spec = VisualSpec(
            problem_version=1,
            elements=(
                PointElement(id="p_A", x=150, y=480, label="A", bindings=("A",)),
                PointElement(id="p_B", x=150, y=180, label="B", bindings=("B",)),
                PointElement(id="p_C", x=550, y=480, label="C", bindings=("C",)),
                SegmentElement(
                    id="s_AB",
                    from_point="p_A",
                    to_point="p_B",
                    label="3 cm",
                    bindings=("AB", "c1"),
                ),
                SegmentElement(
                    id="s_AC",
                    from_point="p_A",
                    to_point="p_C",
                    label="4 cm",
                    bindings=("AC", "c2"),
                ),
                SegmentElement(
                    id="s_BC",
                    from_point="p_B",
                    to_point="p_C",
                    label=None,
                    bindings=("BC",),
                ),
                RightAngleMarkerElement(
                    id="ram_c3",
                    vertex="p_A",
                    arm1="s_AB",
                    arm2="s_AC",
                    bindings=("c3",),
                ),
            ),
            layout=ViewportLayout(width=800, height=600),
        )
        res = validator.validate_spec(spec, data, req)
        assert res.is_valid is False
        assert any("label is missing or empty" in f for f in res.findings)

    def test_sverr_002_003_terminal_dto_serialization_with_null_necessity(self):
        """SVERR-002 / SVERR-003 (C12): Terminal DTOs allow necessity=None without validation error."""
        from uuid import uuid4

        from app.schemas.stem_visual import (
            VisualGenerationDecided,
            VisualGenerationFailed,
            VisualStatus,
        )

        decided = VisualGenerationDecided(
            job_id=str(uuid4()),
            correlation_id=str(uuid4()),
            question_snapshot_hash="hash_01",
            status=VisualStatus.BLOCKED_BY_QUESTION,
            necessity=None,
            decision_reason="Hash mismatch on untrusted snapshot",
        )
        assert decided.necessity is None
        json_data = decided.model_dump_json()
        assert "necessity" in json_data

        failed = VisualGenerationFailed(
            job_id=str(uuid4()),
            correlation_id=str(uuid4()),
            visual_id="vis_02",
            question_snapshot_hash="hash_02",
            failed_stage="G1",
            error_code="BLOCKED_BY_QUESTION",
            necessity=None,
        )
        assert failed.necessity is None


@pytest.mark.asyncio
class TestFullPipelineG6G10:
    """Tests executing full vertical slice from G0 to G10."""

    async def test_full_pipeline_produces_review_required_and_artifacts(self, tmp_path):
        from app.services.stem_visual.artifact_store import LocalArtifactStore

        store = LocalArtifactStore(base_dir=tmp_path / "artifacts")
        pipeline = StemVisualPipeline(artifact_store=store)

        snapshot = make_snapshot(
            "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC."
        )
        result = await pipeline.run_full_pipeline(
            snapshot=snapshot,
            policy=VisualPolicy.REQUIRED,
            job_id="job_test_full",
            visual_id="vis_test_full",
            visual_version=1,
        )

        assert result.is_successful is True
        assert result.status == VisualStatus.REVIEW_REQUIRED
        assert result.manifest is not None
        assert result.manifest.output_ref is not None
        assert result.manifest.output_ref.checksum_sha256 != ""
        assert len(result.manifest.verification_reports) == 3  # G7, G8, G9

        # Verify artifacts exist on disk
        artifact_dir = tmp_path / "artifacts" / "job_test_full" / "vis_test_full" / "v1"
        assert (artifact_dir / "problem.json").exists()
        assert (artifact_dir / "requirement.json").exists()
        assert (artifact_dir / "spec.json").exists()
        assert (artifact_dir / "output.svg").exists()
        assert (artifact_dir / "verification.json").exists()
        assert (artifact_dir / "manifest.json").exists()


def make_sample_pipeline_objects() -> tuple:
    from app.schemas.stem_visual import (
        LengthConstraint,
        PointElement,
        PointObject,
        ProblemData,
        ProblemUnknown,
        RightAngleConstraint,
        RightAngleMarkerElement,
        SegmentElement,
        SegmentObject,
        TriangleObject,
        ViewportLayout,
        VisualSpec,
    )
    from app.services.stem_visual.requirement_builder import DefaultRequirementBuilder

    snapshot = make_snapshot(
        "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC."
    )
    data = ProblemData(
        problem_version=1,
        objects=(
            PointObject(id="A"),
            PointObject(id="B"),
            PointObject(id="C"),
            SegmentObject(id="AB", endpoints=("A", "B")),
            SegmentObject(id="AC", endpoints=("A", "C")),
            SegmentObject(id="BC", endpoints=("B", "C")),
            TriangleObject(id="ABC", vertices=("A", "B", "C")),
        ),
        constraints=(
            LengthConstraint(
                id="c1", target="AB", value=3.0, unit="cm", source="given"
            ),
            LengthConstraint(
                id="c2", target="AC", value=4.0, unit="cm", source="given"
            ),
            RightAngleConstraint(
                id="c3", vertex="A", arms=("AB", "AC"), source="given"
            ),
        ),
        unknowns=(ProblemUnknown(target="BC", quantity="length"),),
    )
    req_res = DefaultRequirementBuilder().build_requirement(
        data, policy=VisualPolicy.REQUIRED
    )
    spec = VisualSpec(
        problem_version=1,
        elements=(
            PointElement(id="p_A", x=150, y=480, label="A", bindings=("A",)),
            PointElement(id="p_B", x=150, y=180, label="B", bindings=("B",)),
            PointElement(id="p_C", x=550, y=480, label="C", bindings=("C",)),
            SegmentElement(
                id="s_AB",
                from_point="p_A",
                to_point="p_B",
                label="3 cm",
                bindings=("AB", "c1"),
            ),
            SegmentElement(
                id="s_AC",
                from_point="p_A",
                to_point="p_C",
                label="4 cm",
                bindings=("AC", "c2"),
            ),
            SegmentElement(
                id="s_BC",
                from_point="p_B",
                to_point="p_C",
                label="BC = ?",
                bindings=("BC",),
            ),
            RightAngleMarkerElement(
                id="ram_c3", vertex="p_A", arm1="s_AB", arm2="s_AC", bindings=("c3",)
            ),
        ),
        layout=ViewportLayout(width=800, height=600),
    )
    return snapshot, data, req_res.requirement, spec


class TestDownstreamVerifierNegativeProbes:
    """Rigorous negative tests verifying G7, G8, G9 fail closed on malicious/corrupted outputs."""

    def test_g7_fails_when_svg_has_no_shapes_or_is_empty(self):
        from app.services.stem_visual.verifier import DefaultVisualVerifier
        from app.services.stem_visual_stages import RenderResult

        snapshot, data, req, spec = make_sample_pipeline_objects()
        verifier = DefaultVisualVerifier()
        # Empty SVG with no geometry shapes
        empty_svg = (
            b'<svg xmlns="http://www.w3.org/2000/svg" width="600" height="450"></svg>'
        )
        render_res = RenderResult(
            is_successful=True,
            output_bytes=empty_svg,
            rendered_elements=(),
            width=600,
            height=450,
        )

        reports = verifier.verify_output(
            snapshot=snapshot,
            problem_data=data,
            requirement=req,
            spec=spec,
            render_result=render_res,
        )
        g7 = next(r for r in reports if r.gate_id == "G7")
        assert g7.passed is False
        assert g7.error_code == "VISUAL_VERIFICATION_FAILED"
        assert any(
            "no geometric shapes" in f or "missing in SVG DOM" in f for f in g7.findings
        )

    def test_g7_fails_when_label_clipped_outside_viewport(self):
        import re

        from app.services.stem_visual.renderer import TrustedSvgRenderer
        from app.services.stem_visual.verifier import DefaultVisualVerifier
        from app.services.stem_visual_stages import RenderResult

        snapshot, data, req, spec = make_sample_pipeline_objects()
        renderer = TrustedSvgRenderer()
        good_render = renderer.render(spec)

        # Corrupt one <text> element to be placed outside viewport
        corrupt_svg = re.sub(
            rb'<text id="lbl_([^"]+)" class="([^"]+)" x="[^"]+" y="[^"]+"',
            rb'<text id="lbl_\1" class="\2" x="9999.0" y="9999.0"',
            good_render.output_bytes,
            count=1,
        )
        assert b'x="9999.0"' in corrupt_svg
        render_res = RenderResult(
            is_successful=True,
            output_bytes=corrupt_svg,
            rendered_elements=good_render.rendered_elements,
            width=good_render.width,
            height=good_render.height,
        )

        verifier = DefaultVisualVerifier()
        reports = verifier.verify_output(
            snapshot=snapshot,
            problem_data=data,
            requirement=req,
            spec=spec,
            render_result=render_res,
        )
        g7 = next(r for r in reports if r.gate_id == "G7")
        assert g7.passed is False
        assert any("G7 Clipping failure" in f for f in g7.findings)

    def test_g8_fails_when_rendered_label_changes_given_quantity(self):
        from app.services.stem_visual.renderer import TrustedSvgRenderer
        from app.services.stem_visual.verifier import DefaultVisualVerifier
        from app.services.stem_visual_stages import RenderResult

        snapshot, data, req, spec = make_sample_pipeline_objects()
        renderer = TrustedSvgRenderer()
        good_render = renderer.render(spec)

        # Corrupt 3 cm into 99 cm in rendered SVG
        corrupt_svg = good_render.output_bytes.replace(b">3 cm<", b">99 cm<")
        assert b">99 cm<" in corrupt_svg

        render_res = RenderResult(
            is_successful=True,
            output_bytes=corrupt_svg,
            rendered_elements=good_render.rendered_elements,
            width=good_render.width,
            height=good_render.height,
        )

        verifier = DefaultVisualVerifier()
        reports = verifier.verify_output(
            snapshot=snapshot,
            problem_data=data,
            requirement=req,
            spec=spec,
            render_result=render_res,
        )
        g8 = next(r for r in reports if r.gate_id == "G8")
        assert g8.passed is False
        assert g8.error_code == "CONSISTENCY_FAILED"
        assert any(
            "does not match expected given constraint value '3'" in f
            for f in g8.findings
        )

    def test_g9_fails_when_metadata_or_note_exposes_final_answer(self):
        from app.services.stem_visual.renderer import TrustedSvgRenderer
        from app.services.stem_visual.verifier import DefaultVisualVerifier
        from app.services.stem_visual_stages import RenderResult

        snapshot, data, req, spec = make_sample_pipeline_objects()
        renderer = TrustedSvgRenderer()
        good_render = renderer.render(spec)

        # Inject sneaky metadata and annotation notes containing the final answer (5 cm)
        leak_svg_1 = good_render.output_bytes.replace(
            b"</svg>",
            b"<metadata>final_answer=5 cm</metadata></svg>",
        )
        leak_svg_2 = good_render.output_bytes.replace(
            b"</svg>",
            b'<text id="note" x="100" y="100">5 cm</text></svg>',
        )

        verifier = DefaultVisualVerifier()

        # Probe 1: metadata leak
        rep1 = verifier.verify_output(
            snapshot=snapshot,
            problem_data=data,
            requirement=req,
            spec=spec,
            render_result=RenderResult(
                is_successful=True,
                output_bytes=leak_svg_1,
                rendered_elements=good_render.rendered_elements,
                width=good_render.width,
                height=good_render.height,
            ),
        )
        g9_1 = next(r for r in rep1 if r.gate_id == "G9")
        assert g9_1.passed is False
        assert g9_1.error_code == "ANSWER_LEAKAGE_DETECTED"
        assert any("exposed inside <metadata" in f for f in g9_1.findings)

        # Probe 2: text note leak
        rep2 = verifier.verify_output(
            snapshot=snapshot,
            problem_data=data,
            requirement=req,
            spec=spec,
            render_result=RenderResult(
                is_successful=True,
                output_bytes=leak_svg_2,
                rendered_elements=good_render.rendered_elements,
                width=good_render.width,
                height=good_render.height,
            ),
        )
        g9_2 = next(r for r in rep2 if r.gate_id == "G9")
        assert g9_2.passed is False
        assert g9_2.error_code == "ANSWER_LEAKAGE_DETECTED"
        assert any("detected in text note 'note'" in f for f in g9_2.findings)

    def test_g7_fails_when_all_labels_removed_from_svg(self):
        """OUT-01 / Section 16.3: SVG where all <text> elements are removed must fail G7."""
        import re

        from app.services.stem_visual.renderer import TrustedSvgRenderer
        from app.services.stem_visual.verifier import DefaultVisualVerifier
        from app.services.stem_visual_stages import RenderResult

        snapshot, data, req, spec = make_sample_pipeline_objects()
        renderer = TrustedSvgRenderer()
        good_render = renderer.render(spec)

        # Strip all <text ...>...</text> tags from SVG
        no_labels_svg = re.sub(
            rb"<text[^>]*>.*?</text>", rb"", good_render.output_bytes
        )
        assert b"<text" not in no_labels_svg

        verifier = DefaultVisualVerifier()
        reports = verifier.verify_output(
            snapshot=snapshot,
            problem_data=data,
            requirement=req,
            spec=spec,
            render_result=RenderResult(
                is_successful=True,
                output_bytes=no_labels_svg,
                rendered_elements=good_render.rendered_elements,
                width=good_render.width,
                height=good_render.height,
            ),
        )
        g7 = next(r for r in reports if r.gate_id == "G7")
        assert g7.passed is False
        assert any(
            "missing from rendered SVG DOM" in f or "missing in SVG DOM" in f
            for f in g7.findings
        )

    def test_g8_fails_when_unit_mismatches_cm_vs_m(self):
        """OUT-03 / Section 16.3: Replacing '3 cm' with '3 m' must fail G8 consistency."""
        from app.services.stem_visual.renderer import TrustedSvgRenderer
        from app.services.stem_visual.verifier import DefaultVisualVerifier
        from app.services.stem_visual_stages import RenderResult

        snapshot, data, req, spec = make_sample_pipeline_objects()
        renderer = TrustedSvgRenderer()
        good_render = renderer.render(spec)

        # Corrupt unit from 3 cm to 3 m
        corrupt_svg = good_render.output_bytes.replace(b">3 cm<", b">3 m<")
        assert b">3 m<" in corrupt_svg

        verifier = DefaultVisualVerifier()
        reports = verifier.verify_output(
            snapshot=snapshot,
            problem_data=data,
            requirement=req,
            spec=spec,
            render_result=RenderResult(
                is_successful=True,
                output_bytes=corrupt_svg,
                rendered_elements=good_render.rendered_elements,
                width=good_render.width,
                height=good_render.height,
            ),
        )
        g8 = next(r for r in reports if r.gate_id == "G8")
        assert g8.passed is False
        assert g8.error_code == "CONSISTENCY_FAILED"
        assert any("missing expected unit 'cm'" in f for f in g8.findings)

    def test_g9_fails_when_data_answer_attribute_leaks_answer(self):
        """OUT-04 / Section 16.3: Attribute data-answer='5 cm' on element must fail G9."""
        from app.services.stem_visual.renderer import TrustedSvgRenderer
        from app.services.stem_visual.verifier import DefaultVisualVerifier
        from app.services.stem_visual_stages import RenderResult

        snapshot, data, req, spec = make_sample_pipeline_objects()
        renderer = TrustedSvgRenderer()
        good_render = renderer.render(spec)

        # Inject sneaky attribute data-answer="5 cm"
        leak_svg = good_render.output_bytes.replace(
            b'<line id="s_AB"',
            b'<line id="s_AB" data-answer="5 cm"',
        )
        assert b'data-answer="5 cm"' in leak_svg

        verifier = DefaultVisualVerifier()
        reports = verifier.verify_output(
            snapshot=snapshot,
            problem_data=data,
            requirement=req,
            spec=spec,
            render_result=RenderResult(
                is_successful=True,
                output_bytes=leak_svg,
                rendered_elements=good_render.rendered_elements,
                width=good_render.width,
                height=good_render.height,
            ),
        )
        g9 = next(r for r in reports if r.gate_id == "G9")
        assert g9.passed is False
        assert g9.error_code == "ANSWER_LEAKAGE_DETECTED"
        assert any("exposed in attribute 'data-answer'" in f for f in g9.findings)


@pytest.mark.asyncio
class TestArtifactStoreImmutability:
    """Verify artifact store enforces immutable versions and prevents overwrite with different bytes."""

    async def test_cannot_overwrite_existing_version_with_different_content(
        self, tmp_path
    ):
        from app.schemas.stem_visual import VisualVerificationReport
        from app.services.stem_visual.artifact_store import LocalArtifactStore
        from app.services.stem_visual.renderer import TrustedSvgRenderer
        from app.services.stem_visual_stages import RenderResult

        store = LocalArtifactStore(base_dir=tmp_path / "artifacts")
        snapshot, data, req, spec = make_sample_pipeline_objects()

        renderer = TrustedSvgRenderer()
        render_res = renderer.render(spec)

        reports = (
            VisualVerificationReport(gate_id="G7", passed=True),
            VisualVerificationReport(gate_id="G8", passed=True),
            VisualVerificationReport(gate_id="G9", passed=True),
        )

        # First persist: v1 succeeds
        res1 = await store.persist_visual_artifacts(
            job_id="job_immutability",
            visual_id="vis_immutability",
            visual_version=1,
            snapshot=snapshot,
            problem_data=data,
            requirement=req,
            spec=spec,
            render_result=render_res,
            verification_reports=reports,
            status=VisualStatus.REVIEW_REQUIRED,
        )
        assert res1.is_successful is True

        # Second persist with DIFFERENT output bytes at same v1 must FAIL
        different_render = RenderResult(
            is_successful=True,
            output_bytes=b"<svg>different</svg>",
            rendered_elements=(),
            width=600,
            height=450,
        )
        res2 = await store.persist_visual_artifacts(
            job_id="job_immutability",
            visual_id="vis_immutability",
            visual_version=1,
            snapshot=snapshot,
            problem_data=data,
            requirement=req,
            spec=spec,
            render_result=different_render,
            verification_reports=reports,
            status=VisualStatus.REVIEW_REQUIRED,
        )
        assert res2.is_successful is False
        assert res2.detail_code == "ARTIFACT_VERSION_CONFLICT"
