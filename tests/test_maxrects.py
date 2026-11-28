"""Tests for the MaxRects packing engine."""

import pytest

from uatlasgen.core.packing.maxrects import Rectangle, pack_rectangles


def assert_non_overlapping(placements, padding=0):
    for index, first in enumerate(placements):
        for second in placements[index + 1:]:
            assert (first.x + first.width + padding <= second.x - padding
                    or second.x + second.width + padding <= first.x - padding
                    or first.y + first.height + padding <= second.y - padding
                    or second.y + second.height + padding <= first.y - padding)


def test_packs_multiple_rectangles_without_overlap():
    items = [Rectangle("a", 6, 4), Rectangle("b", 4, 4), Rectangle("c", 2, 5)]
    result = pack_rectangles(items, 10, 10)
    assert [item.id for item in result] == ["a", "b", "c"]
    assert_non_overlapping(result)


def test_rotation_is_used_when_required():
    result = pack_rectangles([Rectangle("tall", 3, 7)], 7, 3, allow_rotation=True)
    assert result[0].rotation == 90
    assert (result[0].width, result[0].height) == (7, 3)


def test_rotation_disabled_rejects_unfit_rectangle():
    with pytest.raises(ValueError, match="could not fit"):
        pack_rectangles([Rectangle("tall", 3, 7)], 7, 3)


def test_padding_is_reserved_around_each_rectangle():
    result = pack_rectangles(
        [Rectangle("a", 3, 3), Rectangle("b", 3, 3)], 10, 5, padding=1)
    assert_non_overlapping(result, padding=1)


def test_rejects_invalid_dimensions_and_duplicate_ids():
    with pytest.raises(ValueError, match="positive"):
        pack_rectangles([Rectangle("bad", 0, 2)], 10, 10)
    with pytest.raises(ValueError, match="unique"):
        pack_rectangles([Rectangle("x", 1, 1), Rectangle("x", 2, 2)], 10, 10)


@pytest.mark.parametrize("direction", range(4))
def test_accepts_all_filling_positions(direction):
    result = pack_rectangles([Rectangle(1, 2, 2)], 8, 8, filling_position=direction)
    assert result[0].rotation == 0
