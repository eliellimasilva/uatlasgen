"""Tests for game-engine metadata exporters."""

import json

import pytest
from PIL import Image

from uatlasgen.cli import main
from uatlasgen.commands.collage import compose_atlas
from uatlasgen.core.exporters import EXPORT_FORMATS, export_manifest
from uatlasgen.core.schema import read_manifest


def build_atlas(tmp_path):
    first = tmp_path / "leaf.png"
    image = Image.new("RGBA", (6, 5), (0, 0, 0, 0))
    image.paste(Image.new("RGBA", (3, 2), (255, 0, 0, 255)), (1, 1))
    image.save(first)
    second = tmp_path / "fruit.png"
    Image.new("RGBA", (4, 2), (0, 255, 0, 255)).save(second)
    atlas = tmp_path / "atlas.png"
    _, manifest_path, _ = compose_atlas([first, second], atlas, padding=1, trim=True, rotate=90, flip="horizontal")
    return atlas, manifest_path


def test_exporters_write_all_formats(tmp_path):
    _, manifest_path = build_atlas(tmp_path)
    manifest = read_manifest(manifest_path)
    outputs = export_manifest(manifest, EXPORT_FORMATS, tmp_path / "exports")
    assert {path.suffix for path in outputs} == {".json", ".tpsheet", ".atlas"}
    assert len(outputs) == 4

    texturepacker = json.loads((tmp_path / "exports" / "atlas.texturepacker.json").read_text())
    assert texturepacker["meta"]["image"] == "atlas.png"
    frames = texturepacker["frames"]
    assert set(frames) == {"leaf.png", "fruit.png"}
    leaf = frames["leaf.png"]
    assert leaf["trimmed"] is True
    assert leaf["rotated"] is True
    assert leaf["uAtlasGen"] == {"rotation": 90, "flip": "horizontal"}
    assert leaf["sourceSize"] == {"w": 6, "h": 5}

    godot = json.loads((tmp_path / "exports" / "atlas.tpsheet").read_text())
    assert len(godot["frames"]) == 2
    assert {frame["filename"] for frame in godot["frames"]} == {"leaf.png", "fruit.png"}

    libgdx = (tmp_path / "exports" / "atlas.atlas").read_text()
    assert libgdx.startswith("atlas.png\n")
    assert "size: %d, %d" % (manifest["atlas"]["width"], manifest["atlas"]["height"]) in libgdx
    assert "rotate: 90" in libgdx
    assert "uatlasgen_flip: horizontal" in libgdx
    assert "\nleaf\n" in libgdx

    unity = json.loads((tmp_path / "exports" / "atlas.unity.json").read_text())
    assert unity["texture"] == "atlas.png"
    assert len(unity["sprites"]) == 2
    assert {sprite["name"] for sprite in unity["sprites"]} == {"leaf.png", "fruit.png"}
    assert all(sprite["rotation"] == 90 for sprite in unity["sprites"])


def test_export_command_writes_all_formats(tmp_path, monkeypatch):
    _, manifest_path = build_atlas(tmp_path)
    output = tmp_path / "exports"
    monkeypatch.setattr(
        "sys.argv",
        [
            "uatlasgen",
            "export",
            str(manifest_path),
            "--format",
            "all",
            "--output-dir",
            str(output),
        ],
    )
    main()
    assert len(list(output.iterdir())) == 4


@pytest.mark.parametrize("rotation", (180, 270))
@pytest.mark.parametrize("flip", ("vertical", "both"))
def test_exporters_preserve_forced_rotations_and_flips(tmp_path, rotation, flip):
    source = tmp_path / "sprite.png"
    Image.new("RGBA", (5, 3), (10, 20, 30, 255)).save(source)
    atlas = tmp_path / "atlas.png"
    compose_atlas([source], atlas, rotate=rotation, flip=flip)
    manifest = read_manifest(atlas.with_suffix(".json"))
    export_manifest(manifest, EXPORT_FORMATS, tmp_path / "exports")

    texturepacker = json.loads((tmp_path / "exports" / "atlas.texturepacker.json").read_text())
    frame = texturepacker["frames"]["sprite.png"]
    assert frame["uAtlasGen"] == {"rotation": rotation, "flip": flip}
    assert frame["rotated"] is (rotation in (90, 270))

    godot = json.loads((tmp_path / "exports" / "atlas.tpsheet").read_text())
    assert godot["frames"][0]["uAtlasGen"] == {"rotation": rotation, "flip": flip}

    libgdx = (tmp_path / "exports" / "atlas.atlas").read_text()
    assert "rotate: %d" % rotation in libgdx
    assert "uatlasgen_flip: %s" % flip in libgdx

    unity = json.loads((tmp_path / "exports" / "atlas.unity.json").read_text())
    assert unity["sprites"][0]["rotation"] == rotation
    assert unity["sprites"][0]["flip"] == flip
