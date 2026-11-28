"""End-to-end tests for the create command."""

import json
from pathlib import Path

from PIL import Image

from uatlasgen.cli import main
from uatlasgen.imaging.io import open_image

import pytest

ASSETS = Path(__file__).parent / "assets"


def run_create(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["uatlasgen", "create", *map(str, args)])
    main()


def test_create_writes_colormap_and_manifest(tmp_path, monkeypatch):
    output = tmp_path / "map.png"
    run_create(monkeypatch, ASSETS / "components_basic.png", output)

    assert output.is_file()
    manifest_path = tmp_path / "map.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["format"] == "uAtlasGen.ComponentManifest"
    assert manifest["image"] == {"width": 160, "height": 112}
    assert len(manifest["components"]) == 3
    assert all(item["pixels"] > 0 for item in manifest["components"])
    assert len({item["color"] for item in manifest["components"]}) == 3


def test_create_preserves_alpha_and_uses_transparent_background(tmp_path, monkeypatch):
    output = tmp_path / "map.png"
    run_create(monkeypatch, ASSETS / "alpha_levels.png", output, "--threshold", "32")
    result = Image.open(output).convert("RGBA")
    assert result.getpixel((0, 0))[3] == 0
    assert result.getpixel((2, 0))[3] == 0
    assert result.getpixel((3, 0))[3] == 64
    assert result.getpixel((7, 0))[3] == 255


def test_create_supports_custom_manifest_and_background(tmp_path, monkeypatch):
    output = tmp_path / "nested" / "map.png"
    manifest = tmp_path / "metadata" / "components.json"
    run_create(monkeypatch, ASSETS / "components_basic.png", output,
               "--manifest", manifest, "--background", "202020")
    assert output.is_file() and manifest.is_file()
    image = Image.open(output).convert("RGBA")
    assert image.getpixel((0, 0)) == (32, 32, 32, 255)


def test_create_connectivity_changes_diagonal_component_count(tmp_path, monkeypatch):
    four = tmp_path / "four.png"
    eight = tmp_path / "eight.png"
    source = ASSETS / "diagonal_connectivity.png"
    run_create(monkeypatch, source, four, "--connectivity", "4")
    run_create(monkeypatch, source, eight, "--connectivity", "8")
    assert len(json.loads(four.with_suffix(".json").read_text())["components"]) == 2
    assert len(json.loads(eight.with_suffix(".json").read_text())["components"]) == 1


def test_create_rejects_invalid_threshold(tmp_path, monkeypatch):
    import pytest
    output = tmp_path / "map.png"
    with pytest.raises(SystemExit) as error:
        run_create(monkeypatch, ASSETS / "components_basic.png", output, "--threshold", "256")
    assert error.value.code == 2


def test_detailed_fixture_is_readable_and_has_multiple_regions():
    image = Image.open(ASSETS / "foliage_fruit.png").convert("RGBA")
    assert image.size == (320, 240)
    assert image.getchannel("A").getbbox() is not None


JXL_SAMPLES = sorted((Path(__file__).parents[1] / "samples" / "texture.ninja").glob("*.jxl"))


@pytest.mark.parametrize("sample", JXL_SAMPLES, ids=lambda path: path.name)
def test_jxl_samples_decode(sample):
    with open_image(sample) as image:
        assert image.format == "JXL"
        image.load()
        assert image.width > 0 and image.height > 0


def test_jxl_sample_contains_alpha_channel():
    sample = Path(__file__).parents[1] / "samples" / "texture.ninja" / "foliage_10.jxl"
    with open_image(sample) as image:
        assert "A" in image.getbands()
        assert image.getchannel("A").getextrema()[0] < 255


def test_create_accepts_jxl_input_and_preserves_alpha(tmp_path, monkeypatch):
    source = Path(__file__).parents[1] / "samples" / "texture.ninja" / "foliage_10.jxl"
    output = tmp_path / "foliage_colormap.png"
    with open_image(source) as original:
        original_alpha = original.convert("RGBA").getchannel("A").tobytes()
    run_create(monkeypatch, source, output)
    with Image.open(output) as result:
        result_alpha = result.convert("RGBA").getchannel("A").tobytes()
    assert result_alpha == original_alpha
    assert output.with_suffix(".json").is_file()
