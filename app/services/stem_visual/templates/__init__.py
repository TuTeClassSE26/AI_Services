from app.services.stem_visual.templates.advanced import (
    ParsedPiecewise,
    ParsedRationalSign,
    ParsedTransformedConic,
    parse_piecewise,
    parse_rational_sign,
    parse_transformed_conic,
)
from app.services.stem_visual.templates.arbitrary_section import (
    ParsedArbitrarySection,
    parse_arbitrary_section,
)
from app.services.stem_visual.templates.conic import (
    ParsedConicEvidence,
    parse_conic_evidence,
)
from app.services.stem_visual.templates.coordinate import (
    ParsedCoordinateEvidence,
    parse_coordinate_evidence,
)
from app.services.stem_visual.templates.extended_graph import (
    ParsedExtendedGraphEvidence,
    parse_extended_graph_evidence,
)
from app.services.stem_visual.templates.function_graph import (
    ParsedFunctionGraphEvidence,
    parse_function_graph_evidence,
)
from app.services.stem_visual.templates.general_triangle import (
    ParsedGeneralTriangleEvidence,
    parse_general_triangle_evidence,
)
from app.services.stem_visual.templates.line_circle import (
    ParsedLineCircleEvidence,
    parse_line_circle_evidence,
)
from app.services.stem_visual.templates.linear_region import (
    ParsedLinearRegionEvidence,
    ParsedLinearSystemEvidence,
    parse_linear_region_evidence,
    parse_linear_system_evidence,
)
from app.services.stem_visual.templates.number_line import (
    ParsedNumberLineEvidence,
    parse_number_line_evidence,
)
from app.services.stem_visual.templates.right_triangle import (
    ParsedTemplateEvidence,
    TemplateMatchStatus,
    normalize_point_id,
    normalize_unit_length,
    parse_right_triangle_evidence,
    segment_semantic_key,
    triangle_semantic_key,
)
from app.services.stem_visual.templates.round_schematic import (
    ParsedRoundSchematicEvidence,
    parse_round_schematic_evidence,
)
from app.services.stem_visual.templates.schematic import (
    ParsedSchematicEvidence,
    parse_schematic_evidence,
)
from app.services.stem_visual.templates.section_tetrahedron import (
    ParsedSectionEvidence,
    parse_tetrahedron_section_evidence,
)
from app.services.stem_visual.templates.sign_table import (
    ParsedSignTableEvidence,
    parse_sign_table_evidence,
)
from app.services.stem_visual.templates.solid_geometry import (
    ParsedSolidGeometryEvidence,
    SolidEdge,
    parse_solid_geometry_evidence,
)
from app.services.stem_visual.templates.spatial_relations import (
    ParsedSpatialRelationsEvidence,
    parse_spatial_relations_evidence,
)
from app.services.stem_visual.templates.variation_table import (
    ParsedVariationTableEvidence,
    VariationColumn,
    parse_variation_table_evidence,
)
from app.services.stem_visual.templates.venn import (
    ParsedVennEvidence,
    parse_venn_evidence,
)
from app.services.stem_visual.templates.venn_cardinality import (
    ParsedVennCardinalityEvidence,
    parse_venn_cardinality_evidence,
)

AnyParsedEvidence = (
    ParsedTemplateEvidence
    | ParsedGeneralTriangleEvidence
    | ParsedFunctionGraphEvidence
    | ParsedExtendedGraphEvidence
    | ParsedVariationTableEvidence
    | ParsedSolidGeometryEvidence
    | ParsedCoordinateEvidence
    | ParsedConicEvidence
    | ParsedLinearRegionEvidence
    | ParsedLinearSystemEvidence
    | ParsedLineCircleEvidence
    | ParsedNumberLineEvidence
    | ParsedVennEvidence
    | ParsedVennCardinalityEvidence
    | ParsedSpatialRelationsEvidence
    | ParsedSchematicEvidence
    | ParsedRoundSchematicEvidence
    | ParsedSignTableEvidence
    | ParsedSectionEvidence
    | ParsedRationalSign
    | ParsedPiecewise
    | ParsedTransformedConic
    | ParsedArbitrarySection
)

__all__ = [
    "TemplateMatchStatus",
    "ParsedTemplateEvidence",
    "ParsedGeneralTriangleEvidence",
    "ParsedFunctionGraphEvidence",
    "ParsedExtendedGraphEvidence",
    "ParsedVariationTableEvidence",
    "ParsedSolidGeometryEvidence",
    "ParsedCoordinateEvidence",
    "ParsedConicEvidence",
    "ParsedLinearRegionEvidence",
    "ParsedLinearSystemEvidence",
    "ParsedLineCircleEvidence",
    "ParsedNumberLineEvidence",
    "ParsedVennEvidence",
    "ParsedVennCardinalityEvidence",
    "ParsedSpatialRelationsEvidence",
    "ParsedSchematicEvidence",
    "ParsedRoundSchematicEvidence",
    "ParsedSignTableEvidence",
    "ParsedSectionEvidence",
    "ParsedRationalSign",
    "ParsedPiecewise",
    "ParsedTransformedConic",
    "ParsedArbitrarySection",
    "AnyParsedEvidence",
    "SolidEdge",
    "VariationColumn",
    "normalize_point_id",
    "segment_semantic_key",
    "triangle_semantic_key",
    "normalize_unit_length",
    "parse_right_triangle_evidence",
    "parse_general_triangle_evidence",
    "parse_function_graph_evidence",
    "parse_extended_graph_evidence",
    "parse_variation_table_evidence",
    "parse_solid_geometry_evidence",
    "parse_coordinate_evidence",
    "parse_conic_evidence",
    "parse_linear_region_evidence",
    "parse_linear_system_evidence",
    "parse_line_circle_evidence",
    "parse_number_line_evidence",
    "parse_venn_evidence",
    "parse_venn_cardinality_evidence",
    "parse_spatial_relations_evidence",
    "parse_schematic_evidence",
    "parse_round_schematic_evidence",
    "parse_sign_table_evidence",
    "parse_tetrahedron_section_evidence",
    "parse_rational_sign",
    "parse_piecewise",
    "parse_transformed_conic",
    "parse_arbitrary_section",
]
