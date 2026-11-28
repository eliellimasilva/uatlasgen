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
