import pytest

from uatlasgen.core.components import detect_components


def test_four_connectivity_keeps_diagonal_pixels_separate():
    components = detect_components(bytes([255, 0, 0, 255]), 2, 2, connectivity=4)
    assert len(components) == 2
    assert [item.pixel_count for item in components] == [1, 1]


def test_eight_connectivity_joins_diagonal_pixels():
    components = detect_components(bytes([255, 0, 0, 255]), 2, 2, connectivity=8)
    assert len(components) == 1
    assert components[0].pixel_count == 2
    assert (components[0].x, components[0].y, components[0].width, components[0].height) == (0, 0, 2, 2)


def test_threshold_excludes_low_alpha_pixels():
    components = detect_components(bytes([10, 11, 0]), 3, 1, threshold=10, connectivity=4)
    assert len(components) == 1
    assert components[0].pixels == (1,)


def test_trim_edges_shrinks_a_region_using_its_border():
    components = detect_components(bytes([255]) * 25, 5, 5, trim_edges=1)
    assert len(components) == 1
    assert (components[0].x, components[0].y, components[0].width, components[0].height) == (1, 1, 3, 3)
    assert components[0].pixel_count == 9
    expected = [index for index in range(25) if 1 <= index % 5 <= 3 and 1 <= index // 5 <= 3]
    assert sorted(components[0].pixels) == expected


def test_trim_edges_keeps_the_last_pixel_of_a_small_region():
    components = detect_components(bytes([255]) * 25, 5, 5, trim_edges=2)
    assert len(components) == 1
    assert (components[0].x, components[0].y, components[0].width, components[0].height) == (2, 2, 1, 1)


def test_trim_edges_removes_a_region_that_vanishes():
    assert detect_components(bytes([255]) * 25, 5, 5, trim_edges=3) == []


def test_trim_edges_separates_regions_joined_by_a_thin_bridge():
    width, height = 13, 7
    alpha = bytearray(width * height)
    for start in (1, 7):
        for y in range(1, 6):
            for x in range(start, start + 5):
                alpha[y * width + x] = 255
    alpha[3 * width + 6] = 255

    merged = detect_components(bytes(alpha), width, height)
    assert len(merged) == 1

    trimmed = detect_components(bytes(alpha), width, height, trim_edges=1)
    assert [(item.x, item.y, item.width, item.height) for item in trimmed] == [(2, 2, 3, 3), (8, 2, 3, 3)]


def test_trim_edges_treats_the_image_border_as_background():
    components = detect_components(bytes([255]) * 9, 3, 3, trim_edges=1)
    assert len(components) == 1
    assert (components[0].x, components[0].y, components[0].width, components[0].height) == (1, 1, 1, 1)


def test_trim_edges_rejects_negative_amount():
    with pytest.raises(ValueError, match="Edge trim"):
        detect_components(bytes([255]), 1, 1, trim_edges=-1)
