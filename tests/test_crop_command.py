"""Tests for atlas element extraction."""

import json

import pytest
from PIL import Image

from uatlasgen.commands.collage import compose_atlas
from uatlasgen.commands.crop import extract_atlas


def test_crop_round_trip_preserves_pixels_and_reverses_rotation(tmp_path):
    source = tmp_path / "tall.png"
    Image.new("RGBA", (2, 5), (10, 200, 20, 128)).save(source)
    atlas = tmp_path / "atlas.png"
    compose_atlas([source], atlas, allow_rotation=True, size=(5, 2))
    manifest = json.loads(atlas.with_suffix(".json").read_text())
    assert manifest["elements"][0]["rotation"] == 90
    out = tmp_path / "out"
    outputs = extract_atlas(atlas, atlas.with_suffix(".json"), out)
    assert [p.name for p in outputs] == ["tall.png"]
    with Image.open(out / "tall.png") as image:
        assert image.size == (2, 5)
        assert image.getpixel((0, 0)) == (10, 200, 20, 128)


def test_crop_rejects_out_of_bounds_manifest(tmp_path):
    atlas = tmp_path / "atlas.png"
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(atlas)
    manifest = tmp_path / "atlas.json"
    manifest.write_text(
        json.dumps(
            {
                "format": "uAtlasGen.AtlasManifest",
                "atlas": {"width": 4, "height": 4},
                "elements": [{"source": "x.png", "bounds": {"x": 3, "y": 3, "width": 2, "height": 2}, "rotation": 0}],
            }
        )
    )
    with pytest.raises(ValueError, match="extends beyond"):
        extract_atlas(atlas, manifest, tmp_path / "out")


def test_crop_prevents_duplicate_output_names(tmp_path):
    atlas = tmp_path / "atlas.png"
    Image.new("RGBA", (2, 1), (0, 0, 0, 0)).save(atlas)
    manifest = tmp_path / "atlas.json"
    item = {"source": "folder/item.png", "bounds": {"x": 0, "y": 0, "width": 1, "height": 1}, "rotation": 0}
    manifest.write_text(
        json.dumps(
            {
                "format": "uAtlasGen.AtlasManifest",
                "atlas": {"width": 2, "height": 1},
                "elements": [item, dict(item, source="other/item.jxl")],
            }
        )
    )
    with pytest.raises(ValueError, match="same output filename"):
        extract_atlas(atlas, manifest, tmp_path / "out")
