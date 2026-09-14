"""Tests for polygon → AABB conversion (any number of vertices)."""

from app.services.content_processing.image_geometry import polygon_to_aabb


def test_polygon_with_five_points_uses_bounding_rectangle() -> None:
    polygon = [
        [10, 10],
        [30, 8],
        [40, 20],
        [25, 35],
        [5, 22],
    ]

    rect = polygon_to_aabb(polygon, padding=0)

    assert rect is not None
    assert rect.x0 == 5
    assert rect.y0 == 8
    assert rect.x1 == 41
    assert rect.y1 == 36


def test_polygon_padding_and_image_clip() -> None:
    polygon = [[2, 2], [10, 2], [10, 8], [2, 8]]

    rect = polygon_to_aabb(
        polygon, padding=4, image_width=12, image_height=12
    )

    assert rect is not None
    assert rect.x0 == 0
    assert rect.y0 == 0
    assert rect.x1 == 12
    assert rect.y1 == 12


def test_flat_coordinate_list_is_accepted() -> None:
    rect = polygon_to_aabb((0, 0, 8, 0, 8, 4, 0, 4), padding=0)

    assert rect is not None
    assert (rect.x0, rect.y0, rect.x1, rect.y1) == (0, 0, 9, 5)


def test_too_few_points_returns_none() -> None:
    assert polygon_to_aabb([[1, 1]], padding=0) is None
