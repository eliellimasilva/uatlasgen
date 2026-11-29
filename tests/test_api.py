"""Tests for the public Python API."""

import json

import pytest
from PIL import Image

import uatlasgen


def make_image(path, size=(4, 3), color=(255, 0, 0, 255)):
    Image.new("RGBA", size, color).save(path)
    return path


def test_create_component_map_from_path_and_save(tmp_path):
    source = make_image(tmp_path / "source.png")
    result = uatlasgen.create_component_map(source, background="202020")
    assert result.width == 4 and result.height == 3
    assert len(result.components) == 1
    assert result.manifest["source"] == "source.png"
    assert result.image.size == (4, 3)

    output = tmp_path / "nested" / "map.png"
    manifest_path = tmp_path / "nested" / "map.json"
    written, written_manifest = result.save(output, manifest_path)
    assert written == output and written_manifest == manifest_path
    assert output.is_file() and manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["color_map"] == "map.png"
    assert uatlasgen.validate_manifest(manifest) == "component"


def test_create_component_map_accepts_pil_image():
    image = Image.new("RGBA", (3, 3), (0, 0, 0, 0))
    image.putpixel((1, 1), (10, 20, 30, 255))
    result = uatlasgen.create_component_map(image, source_name="memory.png")
    assert result.manifest["source"] == "memory.png"
    assert len(result.components) == 1
    assert result.colors[1].startswith("#")


def test_create_component_map_edge_trim_uses_border_coordinates():
    image = Image.new("RGBA", (9, 9), (0, 0, 0, 0))
    image.paste((10, 200, 30, 255), (2, 2, 7, 7))
    result = uatlasgen.create_component_map(image, mode="edge-trim", edge_trim=1)

    assert len(result.components) == 1
    component = result.components[0]
    assert (component.x, component.y, component.width, component.height) == (3, 3, 3, 3)
    assert result.manifest["settings"]["mode"] == "edge-trim"
    assert result.manifest["settings"]["edge_trim"] == 1
    assert uatlasgen.validate_manifest(result.manifest) == "component"
    assert result.image.getpixel((3, 3))[3] == 255
    assert result.image.getpixel((2, 2))[3] == 0


def test_create_component_map_connected_mode_records_defaults():
    result = uatlasgen.create_component_map(Image.new("RGBA", (2, 2), (1, 2, 3, 255)))
    assert result.manifest["settings"]["mode"] == "connected"
    assert result.manifest["settings"]["edge_trim"] == 0


def test_create_component_map_rejects_invalid_mode_and_edge_trim():
    image = Image.new("RGBA", (2, 2), (1, 2, 3, 255))
    with pytest.raises(ValueError, match="mode must be one of"):
        uatlasgen.create_component_map(image, mode="grid")
    with pytest.raises(ValueError, match="at least 1"):
        uatlasgen.create_component_map(image, mode="edge-trim", edge_trim=0)
    with pytest.raises(ValueError, match="zero or greater"):
        uatlasgen.create_component_map(image, edge_trim=-1)


def test_create_atlas_from_directory_and_export(tmp_path):
    sprites = tmp_path / "sprites"
    sprites.mkdir()
    make_image(sprites / "b.png", (3, 2), (0, 255, 0, 255))
    make_image(sprites / "a.png", (2, 4), (0, 0, 255, 255))
    atlas_path = tmp_path / "out" / "atlas.png"

    result = uatlasgen.create_atlas(
        atlas_path,
        directory=sprites,
        padding=1,
        allow_rotation=True,
        trim=False,
        filling_position="top-to-bottom",
        rotate=0,
        jobs=2,
    )
    assert result.atlas_path == atlas_path
    assert result.manifest_path == atlas_path.with_suffix(".json")
    assert result.count == 2
    assert (result.width, result.height) == result.load_image().size
    assert [element["source"] for element in result.manifest["elements"]] == ["a.png", "b.png"]

    exported = uatlasgen.export_metadata(result.manifest, ("texturepacker", "libgdx"), tmp_path / "exports")
    assert exported.count == 2
    assert {path.suffix for path in exported.files} == {".json", ".atlas"}

    preview = uatlasgen.create_preview(result.atlas_path)
    assert preview.output_path.is_file()

    extracted = uatlasgen.extract_elements(result.atlas_path, tmp_path / "cropped")
    assert extracted.count == 2
    assert {path.name for path in extracted.files} == {"a.png", "b.png"}


def test_create_atlas_accepts_size_string_and_rotate(tmp_path):
    source = make_image(tmp_path / "source.png", (2, 5))
    result = uatlasgen.create_atlas(tmp_path / "atlas.png", [source], size="5x2", rotate=90)
    assert (result.width, result.height) == (5, 2)
    assert result.manifest["elements"][0]["rotation"] == 90


def test_export_metadata_accepts_manifest_path_and_all(tmp_path):
    source = make_image(tmp_path / "source.png", (2, 2))
    result = uatlasgen.create_atlas(tmp_path / "atlas.png", [source])
    exported = uatlasgen.export_metadata(result.manifest_path, ("all",), tmp_path / "exports")
    assert exported.count == 4


def test_load_manifest_validates_file(tmp_path):
    source = make_image(tmp_path / "source.png", (2, 2))
    result = uatlasgen.create_atlas(tmp_path / "atlas.png", [source])
    manifest = uatlasgen.load_manifest(result.manifest_path)
    assert manifest["format"] == "uAtlasGen.AtlasManifest"


def test_create_atlas_requires_a_single_input_mode(tmp_path):
    source = make_image(tmp_path / "source.png")
    with pytest.raises(ValueError, match="not both"):
        uatlasgen.create_atlas(tmp_path / "atlas.png", [source], directory=tmp_path)
    with pytest.raises(ValueError, match="provide"):
        uatlasgen.create_atlas(tmp_path / "atlas.png")


def test_export_metadata_rejects_unknown_format(tmp_path):
    source = make_image(tmp_path / "source.png", (2, 2))
    result = uatlasgen.create_atlas(tmp_path / "atlas.png", [source])
    with pytest.raises(ValueError, match="unknown export format"):
        uatlasgen.export_metadata(result.manifest, ("unknown",), tmp_path / "exports")


def test_build_atlas_from_pil_images_stays_in_memory(tmp_path):
    first = Image.new("RGBA", (4, 3), (255, 0, 0, 255))
    second = Image.new("RGBA", (2, 5), (0, 0, 255, 255))
    result = uatlasgen.build_atlas([first, second], names=["hero.png", "ui.png"], padding=1)

    assert isinstance(result, uatlasgen.AtlasImageResult)
    assert result.count == 2
    assert result.manifest["elements"][0]["source"] == "hero.png"
    assert result.manifest["atlas"]["file"] == "atlas.png"
    assert not list(tmp_path.iterdir())

    output = tmp_path / "nested" / "hero_atlas.png"
    written, manifest_path = result.save(output)
    assert written == output
    assert manifest_path == tmp_path / "nested" / "hero_atlas.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["atlas"]["file"] == "hero_atlas.png"
    assert uatlasgen.validate_manifest(manifest) == "atlas"
    with Image.open(output) as atlas:
        assert atlas.size == (result.width, result.height)


def test_build_atlas_mixes_paths_and_images(tmp_path):
    path = make_image(tmp_path / "leaf.png", (3, 3))
    image = Image.new("RGBA", (1, 1), (1, 2, 3, 255))
    result = uatlasgen.build_atlas([path, image])
    assert [element["source"] for element in result.manifest["elements"]] == ["leaf.png", "image_2.png"]


def test_build_atlas_rejects_name_count_mismatch():
    with pytest.raises(ValueError, match="names must match"):
        uatlasgen.build_atlas([Image.new("RGBA", (1, 1))], names=["a.png", "b.png"])


def test_atlas_image_result_requires_png(tmp_path):
    result = uatlasgen.build_atlas([Image.new("RGBA", (1, 1), (1, 2, 3, 255))])
    with pytest.raises(ValueError, match="png"):
        result.save(tmp_path / "atlas.jpg")


def test_public_exception_hierarchy():
    assert issubclass(uatlasgen.UatlasgenError, Exception)
    assert issubclass(uatlasgen.ManifestError, uatlasgen.UatlasgenError)
    assert issubclass(uatlasgen.ManifestValidationError, uatlasgen.ManifestError)
    assert issubclass(uatlasgen.PackingError, uatlasgen.UatlasgenError)
    assert issubclass(uatlasgen.AtlasError, uatlasgen.UatlasgenError)
    assert issubclass(uatlasgen.ImageLoadError, uatlasgen.UatlasgenError)
    assert issubclass(uatlasgen.ManifestValidationError, ValueError)
    assert issubclass(uatlasgen.ImageLoadError, OSError)


def test_missing_image_raises_image_load_error(tmp_path):
    with pytest.raises(uatlasgen.ImageLoadError):
        uatlasgen.create_component_map(tmp_path / "missing.png")
