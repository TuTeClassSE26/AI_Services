"""Compiler-output grammar checks for dashed geometry and point paths."""

from xml.etree import ElementTree as ET

import pytest
from app.services.stem_visual.native_svg import _check_dash_style, _first_point


def test_native_dash_style_comes_from_compiler_path():
    """A dashed spec cannot turn an undashed compiler path into a valid output."""
    actual = ET.Element("path", {"stroke-dasharray": "2.98883 2.98883"})
    _check_dash_style(actual, True)
    with pytest.raises(ValueError, match="missing dash pattern"):
        _check_dash_style(ET.Element("path"), True)
    with pytest.raises(ValueError, match="Unexpected"):
        _check_dash_style(actual, False)
    with pytest.raises(ValueError, match="Malformed"):
        _check_dash_style(ET.Element("path", {"stroke-dasharray": "0 nan"}), True)


def test_native_point_accepts_dvisvgm_smooth_curve_and_rejects_extra_commands():
    """dvisvgm may shorten the last Bézier segments with the SVG S command."""
    path = (
        "M372.734 18C372.734 15.7891 370.945 14 368.734 14"
        "S364.734 15.7891 364.734 18S366.523 22 368.734 22"
        "S372.734 20.2109 372.734 18Z"
    )
    assert _first_point(path) == (368.734, 18.0)
    with pytest.raises(ValueError, match="Malformed"):
        _first_point(path[:-1] + "L0 0Z")
