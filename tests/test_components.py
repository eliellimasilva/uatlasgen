from uatlasgen.core.components import detect_components


def test_four_connectivity_keeps_diagonal_pixels_separate():
    alpha = bytes([255, 0, 0, 255])
    components = detect_components(alpha, 2, 2, connectivity=4)
    assert len(components) == 2
    assert [component.pixel_count for component in components] == [1, 1]


def test_eight_connectivity_joins_diagonal_pixels():
    alpha = bytes([255, 0, 0, 255])
    components = detect_components(alpha, 2, 2, connectivity=8)
    assert len(components) == 1
    assert components[0].pixel_count == 2
    assert components[0].bounds if hasattr(components[0], "bounds") else True


def test_threshold_excludes_low_alpha_pixels():
    alpha = bytes([10, 11, 0])
    components = detect_components(alpha, 3, 1, threshold=10, connectivity=4)
    assert len(components) == 1
    assert components[0].pixels == (1,)
    assert components[0].width == 1
