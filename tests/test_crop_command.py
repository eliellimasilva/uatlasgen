"""Tests for atlas element extraction."""

import json

import pytest
from PIL import Image

from uatlasgen.commands.crop import extract_atlas
from uatlasgen.commands.collage import compose_atlas


def test_crop_round_trip_preserves_pixels_and_rotation(tmp_path):
    first, second = tmp_path / "wide.png", tmp_path / "tall.png"
    Image.new("RGBA", (5, 2), (200, 10, 20, 255)).save(first)
    Image.new("RGBA", (2, 5), (10, 200, 20, 128)).save(second)
    atlas = tmp_path / "atlas.png"
    compose_atlas([first, second], atlas, allow_rotation=True, size=(7, 5))
    manifest = json.loads(atlas.with_suffix(".json").read_text())
    assert any(item["rotation"] == 90 for item in manifest["elements"])
    out = tmp_path / "out"
    outputs = extract_atlas(atlas, atlas.with_suffix(".json"), out)
    assert {p.name for p in outputs} == {"wide.png", "tall.png"}
    with Image.open(out / "wide.png") as image:
        assert image.size == (5, 2)
        assert image.getpixel((0, 0)) == (200, 10, 20, 255)
    with Image.open(out / "tall.png") as image:
        assert image.size == (2, 5)
        assert image.getpixel((0, 0)) == (10, 200, 20, 128)


def test_crop_rejects_out_of_bounds_manifest(tmp_path):
    atlas = tmp_path / "atlas.png"
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(atlas)
    manifest = tmp_path / "atlas.json"
    manifest.write_text(json.dumps({
        "format": "uAtlasGen.AtlasManifest", "atlas": {"width": 4, "height": 4},
        "elements": [{"source": "x.png", "bounds": {"x": 3, "y": 3, "width": 2, "height": 2}, "rotation": 0}]
    }))
    with pytest.raises(ValueError, match="extends beyond"):
        extract_atlas(atlas, manifest, tmp_path / "out")


def test_crop_prevents_duplicate_output_names(tmp_path):
    atlas = tmp_path / "atlas.png"
    Image.new("RGBA", (2, 1), (0, 0, 0, 0)).save(atlas)
    manifest = tmp_path / "atlas.json"
    item = {"source": "folder/item.png", "bounds": {"x": 0, "y": 0, "width": 1, "height": 1}, "rotation": 0}
    manifest.write_text(json.dumps({
        "format": "uAtlasGen.AtlasManifest", "atlas": {"width": 2, "height": 1},
        "elements": [item, dict(item, source="other/item.jxl")]
    }))
    with pytest.raises(ValueError, match="same output filename"):
        extract_atlas(atlas, manifest, tmp_path / "out")
