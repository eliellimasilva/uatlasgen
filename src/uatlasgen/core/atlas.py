"""Texture atlas composition and input discovery.

This module contains the library-level implementation behind the ``collage``
command. It is independent from ``argparse`` so it can be used directly from
Python code through :mod:`uatlasgen.api`.
"""

from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from PIL import Image

from uatlasgen.core.manifest import AtlasElement, AtlasManifest, Bounds, write_manifest
from uatlasgen.core.packing.maxrects import Rectangle, pack_rectangles
from uatlasgen.errors import AtlasError, PackingError
from uatlasgen.imaging.io import SUPPORTED_EXTENSIONS, open_image

DIRECTIONS = {
    "0": 0,
    "left-to-right": 0,
    "1": 1,
    "right-to-left": 1,
    "2": 2,
    "top-to-bottom": 2,
    "3": 3,
    "bottom-to-top": 3,
}
ROTATIONS = {"0": 0, "90": 90, "180": 180, "270": 270}
FLIPS = ("none", "horizontal", "vertical", "both")
MAX_AUTO_DIMENSION = 16384


def discover_images(
    images: Optional[list[str | Path]] = None,
    directory: Optional[str | Path] = None,
    recursive: bool = False,
) -> list[Path]:
    """Return deterministic image paths from explicit files or a directory."""
    if images is not None and directory is not None:
        raise AtlasError("use either images or a directory, not both")
    if recursive and directory is None:
        raise AtlasError("recursive discovery requires a directory")
    if images is not None:
        paths = [Path(item) for item in images]
    elif directory is not None:
        root = Path(directory)
        if not root.is_dir():
            raise AtlasError("input directory does not exist: %s" % root)
        iterator = root.rglob("*") if recursive else root.iterdir()
        paths = sorted(
            (item for item in iterator if item.is_file() and item.suffix.lower() in SUPPORTED_EXTENSIONS),
            key=lambda item: str(item).casefold(),
        )
    else:
        raise AtlasError("provide images or a directory")
    if not paths:
        raise AtlasError(
            "no supported images found (%s)"
            % ", ".join(sorted(extension.lstrip(".").upper() for extension in SUPPORTED_EXTENSIONS))
        )
    validated = []
    for path in paths:
        if not path.is_file():
            raise AtlasError("input file does not exist: %s" % path)
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise AtlasError("unsupported image extension: %s" % path.suffix)
        validated.append(path)
    return validated


def parse_size(value: str) -> tuple[int, int]:
    """Parse a ``WIDTHxHEIGHT`` maximum atlas size."""
    match = re.fullmatch(r"\s*(\d+)\s*[xX]\s*(\d+)\s*", value or "")
    if not match:
        raise ValueError("size must use WIDTHxHEIGHT, for example 2048x2048")
    width, height = map(int, match.groups())
    if width <= 0 or height <= 0:
        raise ValueError("atlas dimensions must be positive")
    return width, height


def _power_of_two_at_least(value: int) -> int:
    result = 1
    while result < value:
        result *= 2
    return result


def _pack_auto(rectangles, padding, allow_rotation, filling_position):
    """Find the smallest-area power-of-two bin that fits all rectangles."""
    total_area = sum((item.width + 2 * padding) * (item.height + 2 * padding) for item in rectangles)
    min_width = max(
        min(item.width, item.height) + 2 * padding if allow_rotation else item.width + 2 * padding
        for item in rectangles
    )
    min_height = max(
        min(item.width, item.height) + 2 * padding if allow_rotation else item.height + 2 * padding
        for item in rectangles
    )
    widths, heights = [], []
    value = _power_of_two_at_least(min_width)
    while value <= MAX_AUTO_DIMENSION:
        widths.append(value)
        value *= 2
    value = _power_of_two_at_least(min_height)
    while value <= MAX_AUTO_DIMENSION:
        heights.append(value)
        value *= 2
    candidates = sorted(
        (
            (width * height, max(width, height), width, height)
            for width in widths
            for height in heights
            if width * height >= total_area
        ),
        key=lambda item: (item[0], item[1], item[2]),
    )
    for _, _, width, height in candidates:
        try:
            packed = pack_rectangles(rectangles, width, height, padding, allow_rotation, filling_position)
            return packed, width, height
        except ValueError:
            continue
    raise PackingError(
        "could not pack images into an automatic atlas up to %dx%d; "
        "use size to provide larger limits" % (MAX_AUTO_DIMENSION, MAX_AUTO_DIMENSION)
    )


def _extruded_image(image: Image.Image, amount: int) -> Image.Image:
    """Expand an image by replicating its edge pixels."""
    if amount == 0:
        return image
    width, height = image.size
    expanded = Image.new("RGBA", (width + 2 * amount, height + 2 * amount))
    expanded.paste(image, (amount, amount))
    expanded.paste(image.crop((0, 0, 1, height)).resize((amount, height)), (0, amount))
    expanded.paste(image.crop((width - 1, 0, width, height)).resize((amount, height)), (amount + width, amount))
    expanded.paste(image.crop((0, 0, width, 1)).resize((width, amount)), (amount, 0))
    expanded.paste(image.crop((0, height - 1, width, height)).resize((width, amount)), (amount, amount + height))
    for x in (0, amount + width):
        for y in (0, amount + height):
            pixel = image.getpixel((0 if x == 0 else width - 1, 0 if y == 0 else height - 1))
            if not isinstance(pixel, tuple):
                raise AtlasError("expected an RGB or RGBA pixel while extruding")
            expanded.paste(pixel, (x, y, x + amount, y + amount))
    return expanded


def _trim_image(image: Image.Image, threshold: int) -> tuple[Image.Image, Optional[dict[str, int]]]:
    """Remove transparent borders and return the trimmed image and source offsets."""
    alpha = image.getchannel("A")
    if threshold > 0:
        lookup = [0 if value <= threshold else 255 for value in range(256)]
        alpha = alpha.point(lookup)
    bounds = alpha.getbbox()
    if bounds is None:
        raise AtlasError("image has no visible pixels after applying the trim threshold")
    if bounds == (0, 0, image.width, image.height):
        return image, None
    return image.crop(bounds), {
        "x": bounds[0],
        "y": bounds[1],
        "width": bounds[2] - bounds[0],
        "height": bounds[3] - bounds[1],
    }


def _apply_flip(image: Image.Image, flip: str) -> Image.Image:
    if flip == "horizontal":
        return image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if flip == "vertical":
        return image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if flip == "both":
        return image.transpose(Image.Transpose.FLIP_LEFT_RIGHT).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return image


def _rotate_clockwise(image: Image.Image, degrees: int) -> Image.Image:
    if degrees == 90:
        return image.transpose(Image.Transpose.ROTATE_270)
    if degrees == 180:
        return image.transpose(Image.Transpose.ROTATE_180)
    if degrees == 270:
        return image.transpose(Image.Transpose.ROTATE_90)
    return image


@dataclass(frozen=True)
class BuiltAtlas:
    """In-memory atlas image and its manifest, before writing to disk."""

    image: Image.Image
    manifest: AtlasManifest


def _prepare_source(source, trim, trim_threshold, rotate, flip):
    """Decode one source (path or Pillow image) and apply trim/transforms."""
    if isinstance(source, Image.Image):
        image = source.convert("RGBA")
        image.load()
        label = "image"
    else:
        with open_image(source) as opened:
            image = opened.convert("RGBA")
            image.load()
        label = str(source)
    source_size = {"width": image.width, "height": image.height}
    trim_metadata: Optional[dict[str, int]] = None
    if trim:
        try:
            image, trim_metadata = _trim_image(image, trim_threshold)
        except ValueError as exc:
            raise AtlasError("%s: %s" % (label, exc)) from exc
    image = _apply_flip(image, flip)
    image = _rotate_clockwise(image, rotate)
    return source_size, image, trim_metadata


def _source_name(source, index: int, names) -> str:
    if names is not None:
        return names[index]
    if isinstance(source, Image.Image):
        return "image_%d.png" % (index + 1)
    return Path(source).name


def build_atlas(
    sources,
    *,
    names=None,
    atlas_name="atlas.png",
    padding=0,
    allow_rotation=False,
    filling_position=0,
    size=None,
    extrude=0,
    trim=False,
    trim_threshold=0,
    rotate=0,
    flip="none",
    pot=False,
    jobs=1,
) -> BuiltAtlas:
    """Compose sources into an in-memory atlas and manifest without writing.

    ``sources`` may contain filesystem paths, Pillow images, or a mixture of
    both. ``names`` supplies manifest names for in-memory images; paths default
    to their basename. Nothing is written until the caller saves the result.
    """
    if padding < 0:
        raise AtlasError("padding must be zero or greater")
    if extrude < 0:
        raise AtlasError("extrude must be zero or greater")
    if extrude > padding:
        raise AtlasError("extrude cannot exceed padding; increase padding")
    if not 0 <= trim_threshold <= 255:
        raise AtlasError("trim threshold must be between 0 and 255")
    if rotate not in ROTATIONS.values():
        raise AtlasError("rotation must be 0, 90, 180, or 270 degrees")
    if flip not in FLIPS:
        raise AtlasError("flip must be one of: %s" % ", ".join(FLIPS))
    if jobs < 0:
        raise AtlasError("jobs must be zero or greater")
    if jobs == 0:
        jobs = os.cpu_count() or 1
    items = list(sources)
    if not items:
        raise AtlasError("at least one input image is required")
    if names is not None:
        names = list(names)
        if len(names) != len(items):
            raise AtlasError("names must match the number of sources")
    resolved_names = [_source_name(source, index, names) for index, source in enumerate(items)]
    for name in resolved_names:
        if not isinstance(name, str) or not name.strip():
            raise AtlasError("source names must be non-empty strings")

    if jobs == 1 or any(isinstance(source, Image.Image) for source in items):
        results = [_prepare_source(source, trim, trim_threshold, rotate, flip) for source in items]
    else:
        with ThreadPoolExecutor(max_workers=jobs) as executor:
            results = list(
                executor.map(
                    lambda source: _prepare_source(source, trim, trim_threshold, rotate, flip),
                    items,
                )
            )
    loaded: list[dict[str, Any]] = []
    rectangles = []
    for index, (name, (source_size, image, trim_metadata)) in enumerate(zip(resolved_names, results), start=1):
        loaded.append(
            {
                "index": index,
                "name": name,
                "image": image,
                "source_size": source_size,
                "trim": trim_metadata,
            }
        )
        rectangles.append(Rectangle(index, image.width, image.height))
    del results

    if size is None:
        placements, bin_width, bin_height = _pack_auto(rectangles, padding, allow_rotation, filling_position)
    else:
        bin_width, bin_height = size
        placements = pack_rectangles(rectangles, bin_width, bin_height, padding, allow_rotation, filling_position)

    placement_by_id = {item.id: item for item in placements}
    atlas_width = max(item.x + item.width + padding for item in placements)
    atlas_height = max(item.y + item.height + padding for item in placements)
    atlas_width, atlas_height = min(atlas_width, bin_width), min(atlas_height, bin_height)
    if pot:
        pot_width = _power_of_two_at_least(atlas_width)
        pot_height = _power_of_two_at_least(atlas_height)
        if pot_width > bin_width or pot_height > bin_height:
            raise AtlasError(
                "power-of-two atlas %dx%d exceeds the maximum %dx%d; increase size"
                % (pot_width, pot_height, bin_width, bin_height)
            )
        atlas_width, atlas_height = pot_width, pot_height
    atlas = Image.new("RGBA", (atlas_width, atlas_height), (0, 0, 0, 0))
    elements: list[AtlasElement] = []
    for item in loaded:
        placement = placement_by_id[item["index"]]
        image = item["image"]
        if placement.rotation == 90:
            image = image.transpose(Image.Transpose.ROTATE_270)
        expanded = _extruded_image(image, extrude)
        atlas.paste(expanded, (placement.x - extrude, placement.y - extrude))
        bounds: Bounds = {"x": placement.x, "y": placement.y, "width": placement.width, "height": placement.height}
        element: AtlasElement = {
            "id": item["index"],
            "source": item["name"],
            "source_size": item["source_size"],
            "bounds": bounds,
            "uv": {
                "x": placement.x / atlas_width,
                "y": placement.y / atlas_height,
                "width": placement.width / atlas_width,
                "height": placement.height / atlas_height,
            },
            "rotation": (rotate + placement.rotation) % 360,
            "flip": flip,
        }
        if item["trim"] is not None:
            element["trim"] = item["trim"]
        elements.append(element)
        item["image"] = None

    manifest: AtlasManifest = {
        "format": "uAtlasGen.AtlasManifest",
        "version": "1.2",
        "type": "texture-atlas",
        "atlas": {
            "file": Path(atlas_name).name,
            "width": atlas_width,
            "height": atlas_height,
            "padding": padding,
            "extrude": extrude,
        },
        "settings": {
            "filling_position": filling_position,
            "allow_rotation": bool(allow_rotation),
            "max_size": {"width": bin_width, "height": bin_height},
            "auto_size": size is None,
            "trim": bool(trim),
            "trim_threshold": trim_threshold,
            "rotate": rotate,
            "flip": flip,
            "pot": bool(pot),
        },
        "elements": elements,
    }
    return BuiltAtlas(atlas, manifest)


def compose_atlas(
    paths,
    output_path,
    padding=0,
    allow_rotation=False,
    filling_position=0,
    size=None,
    extrude=0,
    trim=False,
    trim_threshold=0,
    rotate=0,
    flip="none",
    pot=False,
    jobs=1,
):
    """Compose images into a transparent PNG atlas and write its JSON manifest."""
    output_path = Path(output_path)
    if output_path.suffix.lower() != ".png":
        raise AtlasError("output atlas must use the .png extension")
    paths = [Path(path) for path in paths]
    output_resolved = output_path.resolve()
    for source_path in paths:
        if source_path.resolve() == output_resolved:
            raise AtlasError("output atlas cannot overwrite an input image")
    built = build_atlas(
        paths,
        atlas_name=output_path.name,
        padding=padding,
        allow_rotation=allow_rotation,
        filling_position=filling_position,
        size=size,
        extrude=extrude,
        trim=trim,
        trim_threshold=trim_threshold,
        rotate=rotate,
        flip=flip,
        pot=pot,
        jobs=jobs,
    )
    manifest_path = output_path.with_suffix(".json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    built.image.save(output_path, format="PNG")
    write_manifest(built.manifest, manifest_path)
    return built.image.size, manifest_path, len(built.manifest["elements"])
