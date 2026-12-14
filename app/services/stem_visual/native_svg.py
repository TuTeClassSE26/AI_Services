"""Shared SVG building blocks for the native SVG renderer."""

from xml.etree import ElementTree as ET

SVG = "{http://www.w3.org/2000/svg}"


# The arrowhead is 10 px long and its tip stops 4 px short of the end point, at the edge of
# the point's dot (r = 4): ending at the centre, the head hides under the dot and the vector
# reads as a blob on the point.
ARROW_MARKER_ATTRS = {
    "id": "vector-arrow",
    "viewBox": "0 0 10 10",
    "refX": "14",
    "refY": "5",
    "markerWidth": "10",
    "markerHeight": "10",
    "orient": "auto",
    "markerUnits": "userSpaceOnUse",
}
ARROW_PATH_ATTRS = {"d": "M 0 0 L 10 5 L 0 10 Z", "fill": "black"}


def add_arrow_marker(definitions: ET.Element) -> None:
    """Add the shared black vector arrowhead to SVG definitions."""
    marker = ET.SubElement(definitions, SVG + "marker", dict(ARROW_MARKER_ATTRS))
    ET.SubElement(marker, SVG + "path", dict(ARROW_PATH_ATTRS))
