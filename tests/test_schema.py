"""Tests for bundled JSON Schemas and the validate command."""

import json
from pathlib import Path

import pytest
from PIL import Image

from uatlasgen.cli import main
from uatlasgen.commands.collage import compose_atlas
from uatlasgen.core.schema import (
    ManifestValidationError,
    detect_manifest_kind,
    load_schema,
    read_manifest,
    validate_manifest,
)

ASSETS = Path(__file__).parent / "assets"


def test_bundled_schemas_load():
    atlas = load_schema("atlas")
    component = load_schema("component")
    assert atlas["properties"]["format"]["const"] == "uAtlasGen.AtlasManifest"
    assert component["properties"]["format"]["const"] == "uAtlasGen.ComponentManifest"


def test_generated_atlas_manifest_validates(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGBA", (2, 2), (1, 2, 3, 255)).save(source)
    atlas = tmp_path / "atlas.png"
    compose_atlas([source], atlas, trim=False)
    manifest = read_manifest(atlas.with_suffix(".json"))
    assert validate_manifest(manifest) == "atlas"
    assert detect_manifest_kind(manifest) == "atlas"


def test_generated_component_manifest_validates(tmp_path, monkeypatch):
    output = tmp_path / "map.png"
    monkeypatch.setattr("sys.argv", ["uatlasgen", "create", str(ASSETS / "components_basic.png"), str(output)])
    main()
    manifest = read_manifest(output.with_suffix(".json"))
    assert validate_manifest(manifest) == "component"


def test_legacy_atlas_manifest_validates():
    manifest = {
        "format": "uAtlasGen.AtlasManifest",
        "version": "1.1",
        "type": "texture-atlas",
        "atlas": {"file": "atlas.png", "width": 4, "height": 4, "padding": 0, "extrude": 0},
        "settings": {
            "filling_position": 0,
            "allow_rotation": False,
            "max_size": {"width": 4, "height": 4},
            "auto_size": False,
        },
        "elements": [
            {
                "id": 1,
                "source": "a.png",
                "source_size": {"width": 2, "height": 2},
                "bounds": {"x": 0, "y": 0, "width": 2, "height": 2},
                "uv": {"x": 0, "y": 0, "width": 0.5, "height": 0.5},
                "rotation": 0,
            }
        ],
    }
    assert validate_manifest(manifest) == "atlas"


def test_empty_component_manifest_validates(tmp_path, monkeypatch):
    source = tmp_path / "empty.png"
    Image.new("RGBA", (2, 2), (0, 0, 0, 0)).save(source)
    output = tmp_path / "map.png"
    monkeypatch.setattr("sys.argv", ["uatlasgen", "create", str(source), str(output)])
    main()
    manifest = read_manifest(output.with_suffix(".json"))
    assert manifest["components"] == []


def test_invalid_manifest_is_rejected():
    with pytest.raises(ManifestValidationError):
        validate_manifest({"format": "uAtlasGen.AtlasManifest", "version": "1.2"})


def test_kind_mismatch_is_rejected(tmp_path):
    manifest = {"format": "uAtlasGen.AtlasManifest"}
    with pytest.raises(ManifestValidationError, match="not a component manifest"):
        validate_manifest(manifest, "component")


def test_validate_command_accepts_valid_manifest(tmp_path, monkeypatch, capsys):
    source = tmp_path / "source.png"
    Image.new("RGBA", (2, 2), (1, 2, 3, 255)).save(source)
    atlas = tmp_path / "atlas.png"
    compose_atlas([source], atlas)
    manifest_path = atlas.with_suffix(".json")
    monkeypatch.setattr("sys.argv", ["uatlasgen", "validate", str(manifest_path)])
    main()
    assert "OK:" in capsys.readouterr().out


def test_validate_command_rejects_invalid_manifest(tmp_path, monkeypatch):
    manifest_path = tmp_path / "bad.json"
    manifest_path.write_text(json.dumps({"format": "uAtlasGen.AtlasManifest"}))
    monkeypatch.setattr("sys.argv", ["uatlasgen", "validate", str(manifest_path)])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 1


def test_validate_command_reports_all_manifests(tmp_path, monkeypatch, capsys):
    source = tmp_path / "source.png"
    Image.new("RGBA", (2, 2), (1, 2, 3, 255)).save(source)
    atlas = tmp_path / "atlas.png"
    compose_atlas([source], atlas)
    good = atlas.with_suffix(".json")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"format": "uAtlasGen.AtlasManifest"}))
    monkeypatch.setattr("sys.argv", ["uatlasgen", "validate", str(good), str(bad)])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 1
    captured = capsys.readouterr()
    assert "OK:" in captured.out
    assert "FAIL:" in captured.err


def test_validate_command_emits_json_report(tmp_path, monkeypatch, capsys):
    source = tmp_path / "source.png"
    Image.new("RGBA", (2, 2), (1, 2, 3, 255)).save(source)
    atlas = tmp_path / "atlas.png"
    compose_atlas([source], atlas)
    good = atlas.with_suffix(".json")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"format": "uAtlasGen.AtlasManifest"}))
    monkeypatch.setattr("sys.argv", ["uatlasgen", "validate", "--json", str(good), str(bad)])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 1
    report = json.loads(capsys.readouterr().out)
    assert report["command"] == "validate"
    assert report["ok"] is False
    assert [item["ok"] for item in report["results"]] == [True, False]
    assert report["results"][1]["error"]
