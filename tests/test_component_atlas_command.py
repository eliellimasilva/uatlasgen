"""End-to-end tests for the atlas-from-components command."""

import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from uatlasgen.cli import main


def run(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["uatlasgen", *map(str, args)])
    main()


def build_source(tmp_path: Path) -> Path:
    source = tmp_path / "components.png"
    image = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((2, 2, 12, 12), fill=(255, 0, 0, 255))
    draw.rectangle((20, 18, 30, 30), fill=(0, 0, 255, 255))
    image.save(source)
    return source


def test_command_packs_components_with_sibling_manifest(tmp_path, monkeypatch, capsys):
    source = build_source(tmp_path)
    color_map = tmp_path / "map.png"
    atlas = tmp_path / "atlas.png"
    run(monkeypatch, "create", source, color_map)
    run(monkeypatch, "atlas-from-components", color_map, "-o", atlas)

    assert atlas.is_file()
    manifest = json.loads(atlas.with_suffix(".json").read_text(encoding="utf-8"))
    assert manifest["format"] == "uAtlasGen.AtlasManifest"
    assert [element["source"] for element in manifest["elements"]] == ["component_1.png", "component_2.png"]
    assert manifest["atlas"]["file"] == "atlas.png"
    assert "Packed 2 component(s)" in capsys.readouterr().out


def test_command_accepts_explicit_manifest_and_packing_options(tmp_path, monkeypatch):
    source = build_source(tmp_path)
    color_map = tmp_path / "map.png"
    atlas = tmp_path / "atlas.png"
    run(monkeypatch, "create", source, color_map)
    run(
        monkeypatch,
        "atlas-from-components",
        color_map,
        "-m",
        color_map.with_suffix(".json"),
        "-o",
        atlas,
        "--padding",
        "2",
        "--pot",
    )

    with Image.open(atlas) as image:
        assert image.width & (image.width - 1) == 0
        assert image.height & (image.height - 1) == 0


def test_command_reports_missing_manifest(tmp_path, monkeypatch):
    color_map = tmp_path / "map.png"
    Image.new("RGBA", (8, 8), (0, 0, 0, 0)).save(color_map)
    with pytest.raises(SystemExit) as error:
        run(monkeypatch, "atlas-from-components", color_map, "-o", tmp_path / "atlas.png")
    assert error.value.code == 2


def test_command_emits_json_report(tmp_path, monkeypatch, capsys):
    source = build_source(tmp_path)
    color_map = tmp_path / "map.png"
    atlas = tmp_path / "atlas.png"
    run(monkeypatch, "create", source, color_map)
    capsys.readouterr()
    run(monkeypatch, "atlas-from-components", color_map, "-o", atlas, "--json")

    report = json.loads(capsys.readouterr().out)
    assert report["command"] == "atlas-from-components"
    assert report["ok"] is True
    assert report["count"] == 2
    assert report["atlas"] == str(atlas)
    assert report["manifest"] == str(atlas.with_suffix(".json"))


def test_command_json_failure_exits_with_status_one(tmp_path, monkeypatch, capsys):
    color_map = tmp_path / "map.png"
    Image.new("RGBA", (8, 8), (0, 0, 0, 0)).save(color_map)
    with pytest.raises(SystemExit) as error:
        run(monkeypatch, "atlas-from-components", color_map, "-o", tmp_path / "atlas.png", "--json")
    assert error.value.code == 1
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is False
    assert "map.json" in report["error"]
