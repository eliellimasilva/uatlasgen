"""Tests for annotated atlas previews."""

import json

import pytest
from PIL import Image

from uatlasgen.commands.collage import compose_atlas
from uatlasgen.commands.preview import render_preview


def test_preview_renders_atlas_bounds(tmp_path):
    source = tmp_path / "leaf.png"
    Image.new("RGBA", (8, 6), (20, 80, 30, 255)).save(source)
    atlas = tmp_path / "atlas.png"
    compose_atlas([source], atlas)
    output = render_preview(atlas, atlas.with_suffix(".json"), tmp_path / "preview.png")
    assert output.is_file()
    with Image.open(output) as result:
        assert result.size == (8, 6)
        assert result.mode == "RGBA"


def test_preview_rejects_dimension_mismatch(tmp_path):
    atlas = tmp_path / "atlas.png"
    Image.new("RGBA", (4, 4)).save(atlas)
    manifest = tmp_path / "atlas.json"
    manifest.write_text(
        json.dumps({"format": "uAtlasGen.AtlasManifest", "atlas": {"width": 2, "height": 2}, "elements": []})
    )
    with pytest.raises(ValueError, match="dimensions do not match"):
        render_preview(atlas, manifest, tmp_path / "preview.png")
