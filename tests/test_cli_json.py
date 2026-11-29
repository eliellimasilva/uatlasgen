"""Every file-producing command shares one machine-readable report shape."""

import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from uatlasgen.cli import main


def run(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["uatlasgen", *map(str, args)])
    main()


def report(capsys):
    return json.loads(capsys.readouterr().out)


def build_source(tmp_path: Path) -> Path:
    source = tmp_path / "components.png"
    image = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((2, 2, 12, 12), fill=(255, 0, 0, 255))
    draw.rectangle((20, 18, 30, 30), fill=(0, 0, 255, 255))
    image.save(source)
    sprite = tmp_path / "sprite.png"
    Image.new("RGBA", (4, 6), (0, 255, 0, 255)).save(sprite)
    return source


def test_all_commands_emit_json_reports(tmp_path, monkeypatch, capsys):
    source = build_source(tmp_path)
    color_map = tmp_path / "map.png"
    atlas = tmp_path / "atlas.png"
    collage_atlas = tmp_path / "collage.png"

    run(monkeypatch, "create", source, color_map, "--json")
    created = report(capsys)
    assert created["command"] == "create" and created["ok"] is True
    assert created["components"] == 2
    assert created["color_map"] == str(color_map)
    assert created["manifest"] == str(color_map.with_suffix(".json"))

    run(monkeypatch, "atlas-from-components", color_map, "-o", atlas, "--json")
    assert report(capsys)["command"] == "atlas-from-components"

    run(monkeypatch, "collage", "-i", tmp_path / "sprite.png", "-o", collage_atlas, "--json")
    collaged = report(capsys)
    assert collaged["command"] == "collage" and collaged["count"] == 1
    assert collaged["atlas"] == str(collage_atlas)

    run(monkeypatch, "crop", atlas, "-o", tmp_path / "cropped", "--json")
    cropped = report(capsys)
    assert cropped["command"] == "crop" and cropped["count"] == 2
    assert cropped["output_dir"] == str(tmp_path / "cropped")

    run(monkeypatch, "preview", atlas, "-o", tmp_path / "preview.png", "--json")
    previewed = report(capsys)
    assert previewed["command"] == "preview" and previewed["ok"] is True
    assert previewed["preview"] == str(tmp_path / "preview.png")

    run(monkeypatch, "export", atlas.with_suffix(".json"), "-o", tmp_path / "exports", "--json")
    exported = report(capsys)
    assert exported["command"] == "export" and exported["count"] >= 1
    assert len(exported["files"]) == exported["count"]

    run(monkeypatch, "validate", color_map.with_suffix(".json"), atlas.with_suffix(".json"), "--json")
    validated = report(capsys)
    assert validated["command"] == "validate" and validated["ok"] is True
    assert [item["ok"] for item in validated["results"]] == [True, True]


def test_json_failure_reports_error_and_exit_status(tmp_path, monkeypatch, capsys):
    with pytest.raises(SystemExit) as error:
        run(monkeypatch, "create", tmp_path / "missing.png", tmp_path / "map.png", "--json")
    assert error.value.code == 1
    failed = report(capsys)
    assert failed["command"] == "create"
    assert failed["ok"] is False
    assert "missing.png" in failed["error"]
