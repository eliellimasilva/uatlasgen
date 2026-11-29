"""Tests for trimming, forced transforms, power-of-two output, and input formats."""

import json

import pytest
from PIL import Image

from uatlasgen.commands.collage import compose_atlas
from uatlasgen.commands.crop import extract_atlas


def make_pattern(path):
    colors = [
        (255, 0, 0, 255),
        (0, 255, 0, 255),
        (0, 0, 255, 255),
        (255, 255, 0, 255),
        (255, 0, 255, 255),
        (0, 255, 255, 255),
    ]
    image = Image.new("RGBA", (3, 2))
    for index, color in enumerate(colors):
        image.putpixel((index % 3, index // 3), color)
    image.save(path)
    return image


def read_manifest(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_atlas_preserves_rgb_under_transparent_pixels(tmp_path):
    source = tmp_path / "transparent_rgb.png"
    image = Image.new("RGBA", (2, 1), (0, 0, 0, 0))
    image.putpixel((0, 0), (255, 0, 0, 0))
    image.putpixel((1, 0), (0, 255, 0, 128))
    image.save(source)
    atlas = tmp_path / "atlas.png"
    compose_atlas([source], atlas)
    with Image.open(atlas) as result:
        assert result.getpixel((0, 0)) == (255, 0, 0, 0)
        assert result.getpixel((1, 0)) == (0, 255, 0, 128)


def test_parallel_loading_matches_sequential(tmp_path):
    paths = []
    for index, color in enumerate([(255, 0, 0, 255), (0, 255, 0, 128), (0, 0, 255, 255)]):
        source = tmp_path / ("source_%d.png" % index)
        Image.new("RGBA", (3 + index, 2 + index), color).save(source)
        paths.append(source)
    atlas = tmp_path / "atlas.png"
    first_dimensions, manifest_path, _ = compose_atlas(paths, atlas, jobs=1)
    first_manifest = read_manifest(manifest_path)
    first_bytes = atlas.read_bytes()
    second_dimensions, _, _ = compose_atlas(paths, atlas, jobs=2)
    assert second_dimensions == first_dimensions
    assert read_manifest(manifest_path) == first_manifest
    assert atlas.read_bytes() == first_bytes


def test_negative_jobs_is_rejected(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGBA", (2, 2), (1, 2, 3, 255)).save(source)
    with pytest.raises(ValueError, match="jobs"):
        compose_atlas([source], tmp_path / "atlas.png", jobs=-1)


def test_trim_removes_transparent_borders_and_records_offsets(tmp_path):
    source = tmp_path / "trim.png"
    image = Image.new("RGBA", (10, 8), (0, 0, 0, 0))
    for x in range(3, 7):
        for y in range(2, 6):
            image.putpixel((x, y), (255, 0, 0, 255))
    image.save(source)
    atlas = tmp_path / "atlas.png"
    dimensions, manifest_path, _ = compose_atlas([source], atlas, trim=True)
    assert dimensions == (4, 4)
    manifest = read_manifest(manifest_path)
    element = manifest["elements"][0]
    assert element["source_size"] == {"width": 10, "height": 8}
    assert element["trim"] == {"x": 3, "y": 2, "width": 4, "height": 4}
    assert element["bounds"] == {"x": 0, "y": 0, "width": 4, "height": 4}
    assert manifest["settings"]["trim"] is True


def test_trim_threshold_ignores_faint_alpha(tmp_path):
    source = tmp_path / "faint.png"
    image = Image.new("RGBA", (5, 5), (0, 0, 0, 10))
    for x in range(1, 4):
        for y in range(1, 4):
            image.putpixel((x, y), (0, 255, 0, 200))
    image.save(source)
    atlas = tmp_path / "atlas.png"
    compose_atlas([source], atlas, trim=True, trim_threshold=32)
    element = read_manifest(atlas.with_suffix(".json"))["elements"][0]
    assert element["trim"] == {"x": 1, "y": 1, "width": 3, "height": 3}


def test_trim_rejects_fully_transparent_image(tmp_path):
    source = tmp_path / "empty.png"
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(source)
    with pytest.raises(ValueError, match="no visible pixels"):
        compose_atlas([source], tmp_path / "atlas.png", trim=True)


def test_crop_can_restore_trimmed_source_size(tmp_path):
    source = tmp_path / "trim.png"
    image = Image.new("RGBA", (10, 8), (0, 0, 0, 0))
    for x in range(3, 7):
        for y in range(2, 6):
            image.putpixel((x, y), (255, 0, 0, 255))
    image.save(source)
    atlas = tmp_path / "atlas.png"
    compose_atlas([source], atlas, trim=True)
    trimmed = extract_atlas(atlas, atlas.with_suffix(".json"), tmp_path / "trimmed")
    restored = extract_atlas(atlas, atlas.with_suffix(".json"), tmp_path / "restored", restore_size=True)
    with Image.open(trimmed[0]) as result:
        assert result.size == (4, 4)
    with Image.open(restored[0]) as result:
        assert result.size == (10, 8)
        assert result.tobytes() == image.tobytes()


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_forced_rotation_is_applied_and_reversible(tmp_path, rotation):
    source = tmp_path / "pattern.png"
    original = make_pattern(source)
    atlas = tmp_path / ("rotated_%d.png" % rotation)
    compose_atlas([source], atlas, rotate=rotation)
    element = read_manifest(atlas.with_suffix(".json"))["elements"][0]
    assert element["rotation"] == rotation
    expected = original.transpose(
        {
            90: Image.Transpose.ROTATE_270,
            180: Image.Transpose.ROTATE_180,
            270: Image.Transpose.ROTATE_90,
        }[rotation]
    )
    with Image.open(atlas) as result:
        assert result.tobytes() == expected.tobytes()
    extracted = extract_atlas(atlas, atlas.with_suffix(".json"), tmp_path / ("out_%d" % rotation))
    with Image.open(extracted[0]) as result:
        assert result.tobytes() == original.tobytes()


@pytest.mark.parametrize("flip", ["horizontal", "vertical", "both"])
def test_flip_is_applied_and_reversible(tmp_path, flip):
    source = tmp_path / "pattern.png"
    original = make_pattern(source)
    atlas = tmp_path / ("flip_%s.png" % flip)
    compose_atlas([source], atlas, flip=flip)
    element = read_manifest(atlas.with_suffix(".json"))["elements"][0]
    assert element["flip"] == flip
    if flip == "horizontal":
        expected = original.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    elif flip == "vertical":
        expected = original.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    else:
        expected = original.transpose(Image.Transpose.FLIP_LEFT_RIGHT).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    with Image.open(atlas) as result:
        assert result.tobytes() == expected.tobytes()
    extracted = extract_atlas(atlas, atlas.with_suffix(".json"), tmp_path / ("out_%s" % flip))
    with Image.open(extracted[0]) as result:
        assert result.tobytes() == original.tobytes()


def test_trim_rotation_flip_and_restore_round_trip(tmp_path):
    source = tmp_path / "pattern.png"
    pattern = make_pattern(source)
    padded = Image.new("RGBA", (7, 6), (0, 0, 0, 0))
    padded.paste(pattern, (2, 2))
    padded.save(source)
    atlas = tmp_path / "atlas.png"
    compose_atlas([source], atlas, trim=True, rotate=270, flip="horizontal")
    extracted = extract_atlas(atlas, atlas.with_suffix(".json"), tmp_path / "out", restore_size=True)
    with Image.open(extracted[0]) as result:
        assert result.size == padded.size
        assert result.tobytes() == padded.tobytes()


def test_pot_rounds_output_dimensions(tmp_path):
    source = tmp_path / "small.png"
    Image.new("RGBA", (3, 2), (1, 2, 3, 255)).save(source)
    atlas = tmp_path / "pot.png"
    dimensions, manifest_path, _ = compose_atlas([source], atlas, pot=True)
    assert dimensions == (4, 2)
    manifest = read_manifest(manifest_path)
    assert manifest["settings"]["pot"] is True
    assert manifest["elements"][0]["uv"]["width"] == 3 / 4


def test_pot_rejects_dimensions_beyond_fixed_size(tmp_path):
    source = tmp_path / "small.png"
    Image.new("RGBA", (3, 2), (1, 2, 3, 255)).save(source)
    with pytest.raises(ValueError, match="power-of-two"):
        compose_atlas([source], tmp_path / "atlas.png", size=(3, 2), pot=True)


@pytest.mark.parametrize(
    "extension,mode",
    [
        (".webp", "RGB"),
        (".bmp", "RGB"),
        (".tga", "RGBA"),
        (".tiff", "RGBA"),
        (".gif", "RGB"),
    ],
)
def test_collage_accepts_common_image_formats(tmp_path, extension, mode):
    source = tmp_path / ("source" + extension)
    color = (10, 20, 30, 255) if mode == "RGBA" else (10, 20, 30)
    Image.new(mode, (2, 3), color).save(source)
    atlas = tmp_path / ("atlas_%s.png" % extension.lstrip("."))
    dimensions, manifest_path, count = compose_atlas([source], atlas)
    assert count == 1
    assert dimensions == (2, 3)
    assert read_manifest(manifest_path)["elements"][0]["source"] == source.name
