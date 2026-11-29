"""Tests for the create -> collage bridge (`build_atlas_from_components`)."""

import json

import pytest
from PIL import Image

import uatlasgen
from uatlasgen.core.component_atlas import extract_component_images


def make_components_image():
    image = Image.new("RGBA", (12, 8), (0, 0, 0, 0))
    image.paste((10, 200, 30, 255), (1, 1, 4, 4))
    image.paste((200, 40, 10, 200), (8, 4, 11, 7))
    return image


def test_build_atlas_from_components_packs_every_component(tmp_path):
    source = uatlasgen.create_component_map(make_components_image())
    atlas = uatlasgen.build_atlas_from_components(source.image, manifest=source.manifest, padding=1)

    assert isinstance(atlas, uatlasgen.AtlasImageResult)
    assert atlas.count == 2
    assert [element["source"] for element in atlas.manifest["elements"]] == [
        "component_1.png",
        "component_2.png",
    ]
    for element in atlas.manifest["elements"]:
        assert (element["bounds"]["width"], element["bounds"]["height"]) == (3, 3)

    first = atlas.manifest["elements"][0]
    bounds = first["bounds"]
    red, green, blue = (int(source.colors[1][index : index + 2], 16) for index in (1, 3, 5))
    assert atlas.image.getpixel((bounds["x"], bounds["y"])) == (red, green, blue, 255)
    assert atlas.image.getpixel((bounds["x"] + 3, bounds["y"]))[3] == 0

    output = tmp_path / "components_atlas.png"
    written, manifest_path = atlas.save(output)
    assert written == output and manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert uatlasgen.validate_manifest(manifest) == "atlas"


def test_build_atlas_from_component_map_path_uses_sibling_manifest(tmp_path):
    source = uatlasgen.create_component_map(make_components_image())
    color_map_path = tmp_path / "map.png"
    source.save(color_map_path)

    atlas = uatlasgen.build_atlas_from_components(color_map_path)
    assert atlas.count == 2
    assert {element["source"] for element in atlas.manifest["elements"]} == {
        "component_1.png",
        "component_2.png",
    }


def test_build_atlas_from_components_accepts_manifest_path(tmp_path):
    source = uatlasgen.create_component_map(make_components_image())
    color_map_path, manifest_path = source.save(tmp_path / "map.png")
    atlas = uatlasgen.build_atlas_from_components(source.image, manifest=manifest_path)
    assert atlas.count == 2


def test_extract_component_images_clears_pixels_outside_the_component():
    image = Image.new("RGBA", (5, 5), (0, 0, 0, 0))
    for x in range(1, 4):
        image.putpixel((x, 1), (0, 0, 255, 255))
    for y in range(2, 4):
        image.putpixel((3, y), (0, 0, 255, 255))
    source = uatlasgen.create_component_map(image)
    entries = extract_component_images(source.image, source.manifest)

    name, component = entries[0]
    assert name == "component_1.png"
    assert component.size == (3, 3)
    assert component.getpixel((0, 0))[3] == 255
    assert component.getpixel((2, 2))[3] == 255
    assert component.getpixel((0, 2))[3] == 0


def test_edge_trim_components_pack_from_trimmed_bounds():
    image = Image.new("RGBA", (9, 9), (0, 0, 0, 0))
    image.paste((10, 200, 30, 255), (2, 2, 7, 7))
    source = uatlasgen.create_component_map(image, mode="edge-trim", edge_trim=1)
    atlas = uatlasgen.build_atlas_from_components(source.image, manifest=source.manifest)
    assert atlas.count == 1
    assert (atlas.width, atlas.height) == (3, 3)
    assert (atlas.manifest["elements"][0]["bounds"]["width"], atlas.manifest["elements"][0]["bounds"]["height"]) == (
        3,
        3,
    )


def test_in_memory_color_map_requires_manifest():
    source = uatlasgen.create_component_map(make_components_image())
    with pytest.raises(ValueError, match="manifest is required"):
        uatlasgen.build_atlas_from_components(source.image)


def test_color_map_size_must_match_manifest():
    source = uatlasgen.create_component_map(make_components_image())
    manifest = dict(source.manifest)
    manifest["image"] = {"width": 13, "height": 8}
    with pytest.raises(uatlasgen.ManifestError, match="13x8"):
        uatlasgen.build_atlas_from_components(source.image, manifest=manifest)


def test_component_color_must_exist_within_bounds():
    source = uatlasgen.create_component_map(make_components_image())
    manifest = json.loads(json.dumps(source.manifest))
    manifest["components"][0]["color"] = "#000001"
    with pytest.raises(uatlasgen.ManifestError, match="not present"):
        uatlasgen.build_atlas_from_components(source.image, manifest=manifest)


def test_component_matching_the_background_color_is_rejected():
    source = uatlasgen.create_component_map(make_components_image(), background="#1F2E3D")
    manifest = json.loads(json.dumps(source.manifest))
    manifest["components"][0]["color"] = "#1F2E3D"
    with pytest.raises(uatlasgen.ManifestError, match="background color"):
        uatlasgen.build_atlas_from_components(source.image, manifest=manifest)


def test_invalid_background_color_in_manifest_is_rejected():
    source = uatlasgen.create_component_map(make_components_image(), background="#1F2E3D")
    manifest = json.loads(json.dumps(source.manifest))
    manifest["settings"]["background"] = "not-a-color"
    with pytest.raises(uatlasgen.ManifestError, match="invalid background color"):
        extract_component_images(source.image, manifest)


def test_out_of_range_bounds_are_rejected():
    source = uatlasgen.create_component_map(make_components_image())
    manifest = json.loads(json.dumps(source.manifest))
    manifest["components"][0]["bounds"]["x"] = 11
    with pytest.raises(uatlasgen.ManifestError, match="exceed the color map"):
        uatlasgen.build_atlas_from_components(source.image, manifest=manifest)
