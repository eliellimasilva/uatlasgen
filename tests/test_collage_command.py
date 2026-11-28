"""End-to-end tests for collage atlas generation."""

import json

from PIL import Image

from uatlasgen.commands.collage import compose_atlas, parse_size


def make_image(path, size, color):
    Image.new("RGBA", size, color).save(path)


def test_compose_writes_atlas_and_manifest(tmp_path):
    first, second = tmp_path / "first.png", tmp_path / "second.png"
    make_image(first, (4, 3), (255, 0, 0, 255))
    make_image(second, (2, 5), (0, 255, 0, 128))
    output = tmp_path / "atlas.png"
    dimensions, manifest_path, count = compose_atlas(
        [first, second], output, padding=1, allow_rotation=True)
    assert output.is_file() and manifest_path.is_file()
    assert count == 2
    with Image.open(output) as atlas:
        assert atlas.size == dimensions
        assert atlas.mode == "RGBA"
        assert atlas.getchannel("A").getextrema()[0] == 0
    manifest = json.loads(manifest_path.read_text())
    assert manifest["format"] == "uAtlasGen.AtlasManifest"
    assert len(manifest["elements"]) == 2
    assert all(item["rotation"] in (0, 90) for item in manifest["elements"])


def test_compose_rotates_and_records_bounds(tmp_path):
    source = tmp_path / "tall.png"
    make_image(source, (3, 7), (12, 34, 56, 255))
    output = tmp_path / "rotated.png"
    compose_atlas([source], output, allow_rotation=True, size=(7, 3))
    manifest = json.loads(output.with_suffix(".json").read_text())
    element = manifest["elements"][0]
    assert element["rotation"] == 90
    assert element["bounds"]["width"] == 7
    assert element["bounds"]["height"] == 3
    with Image.open(output) as atlas:
        assert atlas.size == (7, 3)


def test_fixed_size_is_a_maximum_and_output_is_trimmed(tmp_path):
    source = tmp_path / "small.png"
    make_image(source, (3, 2), (1, 2, 3, 255))
    output = tmp_path / "trimmed.png"
    dimensions, _, _ = compose_atlas([source], output, size=(32, 32))
    assert dimensions == (3, 2)


def test_parse_size():
    assert parse_size("1024x512") == (1024, 512)


def test_parse_size_rejects_invalid_values():
    import pytest
    for value in ("0x10", "10x0", "abc", "10"):
        with pytest.raises(ValueError):
            parse_size(value)


def test_fixed_size_rejects_unfittable_images(tmp_path):
    import pytest
    source = tmp_path / "large.png"
    make_image(source, (20, 20), (255, 255, 255, 255))
    with pytest.raises(ValueError, match="could not fit"):
        compose_atlas([source], tmp_path / "small.png", size=(10, 10))


def test_compose_preserves_source_alpha(tmp_path):
    source = tmp_path / "alpha.png"
    image = Image.new("RGBA", (2, 2), (255, 0, 0, 0))
    image.putpixel((0, 0), (255, 0, 0, 128))
    image.save(source)
    output = tmp_path / "alpha_atlas.png"
    compose_atlas([source], output)
    with Image.open(output) as atlas:
        assert atlas.getpixel((0, 0))[3] == 128



def test_extrusion_replicates_edges_and_writes_uv_metadata(tmp_path):
    source = tmp_path / "edge.png"
    image = Image.new("RGBA", (2, 2), (0, 0, 0, 0))
    image.putpixel((0, 0), (255, 0, 0, 255))
    image.putpixel((1, 0), (0, 255, 0, 255))
    image.putpixel((0, 1), (0, 0, 255, 255))
    image.putpixel((1, 1), (255, 255, 0, 255))
    image.save(source)
    atlas = tmp_path / "extruded.png"
    compose_atlas([source], atlas, padding=2, extrude=1, size=(6, 6))
    manifest = json.loads(atlas.with_suffix(".json").read_text())
    element = manifest["elements"][0]
    assert manifest["version"] == "1.1"
    assert element["source_size"] == {"width": 2, "height": 2}
    assert element["uv"]["width"] == 2 / 6
    x, y = element["bounds"]["x"], element["bounds"]["y"]
    with Image.open(atlas) as result:
        assert result.getpixel((x - 1, y - 1)) == (255, 0, 0, 255)
        assert result.getpixel((x + 2, y + 2)) == (255, 255, 0, 255)


def test_extrusion_must_fit_reserved_padding(tmp_path):
    import pytest
    source = tmp_path / "source.png"
    make_image(source, (2, 2), (1, 2, 3, 255))
    with pytest.raises(ValueError, match="cannot exceed padding"):
        compose_atlas([source], tmp_path / "atlas.png", extrude=1)
