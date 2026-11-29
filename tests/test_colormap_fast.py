"""Tests for the optional NumPy color-map acceleration."""

import pytest
from PIL import Image

import uatlasgen
from uatlasgen.core.components import detect_components
from uatlasgen.imaging.colormap import create_color_map


def make_source():
    image = Image.new("RGBA", (7, 5), (0, 0, 0, 0))
    image.paste((10, 20, 30, 255), (0, 0, 3, 2))
    image.paste((90, 80, 70, 128), (4, 2, 7, 5))
    image.putpixel((5, 3), (1, 2, 3, 40))
    return image


def component_list(image):
    alpha = image.getchannel("A").tobytes()
    return detect_components(alpha, image.width, image.height, use_fast=False)


def test_numpy_and_python_color_maps_agree():
    pytest.importorskip("numpy")
    image = make_source()
    components = component_list(image)
    fast, fast_colors = create_color_map(image, components, background=(1, 2, 3, 255), use_fast=True)
    slow, slow_colors = create_color_map(image, components, background=(1, 2, 3, 255), use_fast=False)
    assert fast.tobytes() == slow.tobytes()
    assert fast_colors == slow_colors


def test_numpy_color_map_preserves_alpha_and_background():
    pytest.importorskip("numpy")
    image = make_source()
    components = component_list(image)
    output, colors = create_color_map(image, components, use_fast=True)
    red, green, blue = (int(colors[1][index : index + 2], 16) for index in (1, 3, 5))
    assert output.getpixel((0, 0)) == (red, green, blue, 255)
    assert output.getpixel((6, 0))[3] == 0
    translucent = create_color_map(image, components, background=(9, 8, 7, 255), use_fast=True)[0]
    assert translucent.getpixel((6, 0)) == (9, 8, 7, 255)
    assert translucent.getpixel((0, 4)) == (9, 8, 7, 255)


def test_fast_color_map_raises_when_requested_but_unavailable(monkeypatch):
    def unavailable(*args, **kwargs):
        raise ImportError("numpy unavailable")

    monkeypatch.setattr("uatlasgen.imaging.colormap._create_color_map_numpy", unavailable)
    image = make_source()
    components = component_list(image)
    with pytest.raises(ImportError):
        create_color_map(image, components, use_fast=True)


def test_fast_color_map_falls_back_when_optional(monkeypatch):
    def unavailable(*args, **kwargs):
        raise ImportError("numpy unavailable")

    monkeypatch.setattr("uatlasgen.imaging.colormap._create_color_map_numpy", unavailable)
    image = make_source()
    components = component_list(image)
    output, colors = create_color_map(image, components, use_fast=None)
    assert output.size == image.size
    assert colors[1].startswith("#")


def test_no_fast_create_component_map_matches_default():
    image = make_source()
    fast = uatlasgen.create_component_map(image)
    slow = uatlasgen.create_component_map(image, use_fast=False)
    assert fast.image.tobytes() == slow.image.tobytes()
    assert fast.colors == slow.colors
    assert fast.manifest == slow.manifest
