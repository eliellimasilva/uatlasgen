"""Manifest-driven extraction of atlas elements.

This module contains the library-level implementation behind the ``crop``
command, without any ``argparse`` dependency.
"""

from __future__ import annotations

from pathlib import Path, PurePath
from typing import Any

from PIL import Image

from uatlasgen.core.manifest import load_atlas_manifest
from uatlasgen.imaging.io import open_image

SUPPORTED_ROTATIONS = (0, 90, 180, 270)
SUPPORTED_FLIPS = ("none", "horizontal", "vertical", "both")


def _undo_rotation(image: Image.Image, rotation: int) -> Image.Image:
    if rotation == 90:
        return image.transpose(Image.Transpose.ROTATE_90)
    if rotation == 180:
        return image.transpose(Image.Transpose.ROTATE_180)
    if rotation == 270:
        return image.transpose(Image.Transpose.ROTATE_270)
    return image


def _undo_flip(image: Image.Image, flip: str) -> Image.Image:
    if flip == "horizontal":
        return image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if flip == "vertical":
        return image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if flip == "both":
        return image.transpose(Image.Transpose.FLIP_LEFT_RIGHT).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return image


def _restore_size(image: Image.Image, element: dict[str, Any], index: int) -> Image.Image:
    source_size = element.get("source_size")
    if not isinstance(source_size, dict):
        raise ValueError("manifest element %d has no source_size for restore_size" % index)
    try:
        source_width, source_height = int(source_size["width"]), int(source_size["height"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("manifest element %d has invalid source_size" % index) from exc
    if source_width <= 0 or source_height <= 0:
        raise ValueError("manifest element %d has invalid source_size" % index)
    trim = element.get("trim")
    if trim is None:
        if image.size != (source_width, source_height):
            raise ValueError(
                "manifest element %d cannot be restored to %dx%d from a %dx%d element"
                % (index, source_width, source_height, image.width, image.height)
            )
        return image
    if not isinstance(trim, dict):
        raise ValueError("manifest element %d has invalid trim metadata" % index)
    try:
        x, y = int(trim["x"]), int(trim["y"])
        width, height = int(trim["width"]), int(trim["height"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("manifest element %d has invalid trim metadata" % index) from exc
    if x < 0 or y < 0 or width <= 0 or height <= 0:
        raise ValueError("manifest element %d has out-of-range trim metadata" % index)
    if x + width > source_width or y + height > source_height:
        raise ValueError("manifest element %d trim metadata exceeds source_size" % index)
    if image.size != (width, height):
        raise ValueError(
            "manifest element %d trim size %dx%d does not match extracted size %dx%d"
            % (index, width, height, image.width, image.height)
        )
    canvas = Image.new("RGBA", (source_width, source_height), (0, 0, 0, 0))
    canvas.paste(image, (x, y))
    return canvas


def extract_atlas(
    atlas_path: str | Path,
    manifest_path: str | Path,
    output_dir: str | Path,
    restore_size: bool = False,
) -> list[Path]:
    """Extract manifest elements as PNG images and undo packing transforms."""
    atlas_path, manifest_path, output_dir = Path(atlas_path), Path(manifest_path), Path(output_dir)
    manifest = load_atlas_manifest(manifest_path)
    metadata = manifest["atlas"]
    with open_image(atlas_path) as opened:
        atlas = opened.convert("RGBA")
        atlas.load()
    if atlas.size != (int(metadata["width"]), int(metadata["height"])):
        raise ValueError(
            "atlas dimensions do not match manifest: image is %dx%d, manifest says %sx%s"
            % (atlas.width, atlas.height, metadata["width"], metadata["height"])
        )

    prepared, filenames = [], set()
    for index, element in enumerate(manifest["elements"], start=1):
        if not isinstance(element, dict):
            raise ValueError("manifest element %d must be an object" % index)
        bounds = element.get("bounds")
        if not isinstance(bounds, dict):
            raise ValueError("manifest element %d has invalid bounds" % index)
        try:
            x, y = int(bounds["x"]), int(bounds["y"])
            width, height = int(bounds["width"]), int(bounds["height"])
            rotation = int(element.get("rotation", 0))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("manifest element %d has invalid coordinates or rotation" % index) from exc
        flip = element.get("flip", "none")
        if x < 0 or y < 0 or width <= 0 or height <= 0:
            raise ValueError("manifest element %d has out-of-range bounds" % index)
        if x + width > atlas.width or y + height > atlas.height:
            raise ValueError("manifest element %d extends beyond atlas dimensions" % index)
        if rotation not in SUPPORTED_ROTATIONS:
            raise ValueError("manifest element %d uses unsupported rotation %d" % (index, rotation))
        if flip not in SUPPORTED_FLIPS:
            raise ValueError("manifest element %d uses unsupported flip %r" % (index, flip))
        source = element.get("source")
        if not isinstance(source, str) or not source.strip():
            raise ValueError("manifest element %d has no source filename" % index)
        filename = PurePath(source.replace("\\", "/")).name
        if not filename or filename in (".", ".."):
            raise ValueError("manifest element %d has an invalid source filename" % index)
        output_name = str(Path(filename).with_suffix(".png"))
        if output_name.casefold() in filenames:
            raise ValueError("multiple manifest elements map to the same output filename: %s" % output_name)
        filenames.add(output_name.casefold())
        prepared.append((x, y, width, height, rotation, flip, output_name, element, index))

    output_dir.mkdir(parents=True, exist_ok=True)
    outputs = []
    for x, y, width, height, rotation, flip, filename, element, index in prepared:
        image = atlas.crop((x, y, x + width, y + height))
        image = _undo_rotation(image, rotation)
        image = _undo_flip(image, flip)
        if restore_size:
            image = _restore_size(image, element, index)
        destination = output_dir / filename
        image.save(destination, format="PNG")
        outputs.append(destination)
    return outputs
