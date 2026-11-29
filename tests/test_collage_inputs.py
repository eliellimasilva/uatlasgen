"""Tests for collage input discovery."""

import pytest

from uatlasgen.commands.collage import discover_images


def test_directory_discovery_is_sorted_and_filters_extensions(tmp_path):
    (tmp_path / "b.PNG").touch()
    (tmp_path / "a.jxl").touch()
    (tmp_path / "ignore.txt").touch()
    result = discover_images(directory=tmp_path)
    assert [path.name for path in result] == ["a.jxl", "b.PNG"]


def test_recursive_discovery_finds_nested_images(tmp_path):
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "leaf.png").touch()
    assert discover_images(directory=tmp_path, recursive=True) == [nested / "leaf.png"]


def test_explicit_paths_keep_user_order(tmp_path):
    first, second = tmp_path / "z.png", tmp_path / "a.jxl"
    first.touch()
    second.touch()
    assert discover_images(images=[first, second]) == [first, second]


def test_recursive_requires_directory():
    with pytest.raises(ValueError, match="requires a directory"):
        discover_images(images=["image.png"], recursive=True)


def test_discovery_rejects_missing_and_unsupported_files(tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        discover_images(images=[tmp_path / "missing.png"])
    unsupported = tmp_path / "image.txt"
    unsupported.touch()
    with pytest.raises(ValueError, match="unsupported"):
        discover_images(images=[unsupported])


def test_discovery_rejects_empty_directory(tmp_path):
    with pytest.raises(ValueError, match="no supported images"):
        discover_images(directory=tmp_path)


def test_discovery_accepts_common_image_formats(tmp_path):
    extensions = [".png", ".jpg", ".jpeg", ".jxl", ".webp", ".tga", ".bmp", ".tif", ".tiff", ".gif"]
    for index, extension in enumerate(extensions):
        (tmp_path / ("image_%d%s" % (index, extension))).touch()
    result = discover_images(directory=tmp_path)
    assert len(result) == len(extensions)
