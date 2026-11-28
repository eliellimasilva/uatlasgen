"""Texture atlas composition command."""

import argparse
import re
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from uatlasgen.core.manifest import write_manifest
from uatlasgen.core.packing.maxrects import Rectangle, pack_rectangles
from uatlasgen.imaging.io import open_image

SUPPORTED_EXTENSIONS = {".png", ".jxl"}
DIRECTIONS = {
    "0": 0, "left-to-right": 0,
    "1": 1, "right-to-left": 1,
    "2": 2, "top-to-bottom": 2,
    "3": 3, "bottom-to-top": 3,
}
MAX_AUTO_DIMENSION = 16384


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register collage command arguments."""
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("-i", "--images", nargs="+", type=Path,
                        help="Input image paths (PNG or JPEG XL)")
    inputs.add_argument("-d", "--directory", type=Path,
                        help="Directory from which input images are collected")
    parser.add_argument("-r", "--recursive", action="store_true",
                        help="Include images in nested directories (requires --directory)")
    parser.add_argument("-o", "--output-atlas", required=True, type=Path,
                        help="Output atlas PNG path")
    parser.add_argument("-f", "--filling-position", default="left-to-right",
                        choices=tuple(DIRECTIONS),
                        help="Packing preference (default: left-to-right)")
    parser.add_argument("-p", "--padding", type=int, default=0,
                        help="Spacing reserved around packed images (default: 0)")
    parser.add_argument("-e", "--extrude", type=int, default=0,
                        help="Replicate edge pixels into reserved padding (default: 0)")
    parser.add_argument("-a", "--allow-rotation", action="store_true",
                        help="Allow 90-degree clockwise rotation")
    parser.add_argument("-s", "--size", metavar="WIDTHxHEIGHT",
                        help="Maximum atlas dimensions; output is trimmed to used bounds")


def discover_images(images=None, directory=None, recursive=False):
    """Return deterministic image paths from explicit files or a directory."""
    if images is not None and directory is not None:
        raise ValueError("use either --images or --directory, not both")
    if recursive and directory is None:
        raise ValueError("--recursive requires --directory")
    if images is not None:
        paths = [Path(item) for item in images]
    elif directory is not None:
        root = Path(directory)
        if not root.is_dir():
            raise ValueError("input directory does not exist: %s" % root)
        iterator = root.rglob("*") if recursive else root.iterdir()
        paths = sorted((item for item in iterator if item.is_file()
                        and item.suffix.lower() in SUPPORTED_EXTENSIONS),
                       key=lambda item: str(item).casefold())
    else:
        raise ValueError("provide --images or --directory")
    if not paths:
        raise ValueError("no supported images found (PNG and JPEG XL are supported)")
    validated = []
    for path in paths:
        if not path.is_file():
            raise ValueError("input file does not exist: %s" % path)
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise ValueError("unsupported image extension: %s" % path.suffix)
        validated.append(path)
    return validated


def parse_size(value):
    """Parse a WIDTHxHEIGHT maximum atlas size."""
    match = re.fullmatch(r"\s*(\d+)\s*[xX]\s*(\d+)\s*", value or "")
    if not match:
        raise ValueError("size must use WIDTHxHEIGHT, for example 2048x2048")
    width, height = map(int, match.groups())
    if width <= 0 or height <= 0:
        raise ValueError("atlas dimensions must be positive")
    return width, height


def _power_of_two_at_least(value):
    result = 1
    while result < value:
        result *= 2
    return result


def _pack_auto(rectangles, padding, allow_rotation, filling_position):
    """Find the smallest-area power-of-two bin that fits all rectangles."""
    total_area = sum((item.width + 2 * padding) * (item.height + 2 * padding)
                     for item in rectangles)
    min_width = max(min(item.width, item.height) + 2 * padding
                    if allow_rotation else item.width + 2 * padding
                    for item in rectangles)
    min_height = max(min(item.width, item.height) + 2 * padding
                     if allow_rotation else item.height + 2 * padding
                     for item in rectangles)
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
        ((width * height, max(width, height), width, height)
         for width in widths for height in heights if width * height >= total_area),
        key=lambda item: (item[0], item[1], item[2]))
    for _, _, width, height in candidates:
        try:
            packed = pack_rectangles(
                rectangles, width, height, padding, allow_rotation, filling_position)
            return packed, width, height
        except ValueError:
            continue
    raise ValueError(
        "could not pack images into an automatic atlas up to %dx%d; "
        "use --size to provide larger limits" %
        (MAX_AUTO_DIMENSION, MAX_AUTO_DIMENSION))


def _extruded_image(image, amount):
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
            expanded.paste(pixel, (x, y, x + amount, y + amount))
    return expanded


def compose_atlas(paths, output_path, padding=0, allow_rotation=False,
                  filling_position=0, size=None, extrude=0):
    """Compose images into a transparent PNG atlas and write its JSON manifest."""
    if padding < 0:
        raise ValueError("padding must be zero or greater")
    if extrude < 0:
        raise ValueError("extrude must be zero or greater")
    if extrude > padding:
        raise ValueError("extrude cannot exceed padding; increase --padding")
    if not paths:
        raise ValueError("at least one input image is required")
    output_path = Path(output_path)
    if output_path.suffix.lower() != ".png":
        raise ValueError("output atlas must use the .png extension")
    output_resolved = output_path.resolve()
    loaded, rectangles = [], []
    for index, path in enumerate(paths, start=1):
        source_path = Path(path)
        if source_path.resolve() == output_resolved:
            raise ValueError("output atlas cannot overwrite an input image")
        with open_image(source_path) as opened:
            image = opened.convert("RGBA")
            image.load()
        loaded.append((index, source_path, image))
        rectangles.append(Rectangle(index, image.width, image.height))

    if size is None:
        placements, bin_width, bin_height = _pack_auto(
            rectangles, padding, allow_rotation, filling_position)
    else:
        bin_width, bin_height = size
        placements = pack_rectangles(
            rectangles, bin_width, bin_height, padding, allow_rotation, filling_position)

    placement_by_id = {item.id: item for item in placements}
    atlas_width = max(item.x + item.width + padding for item in placements)
    atlas_height = max(item.y + item.height + padding for item in placements)
    atlas_width, atlas_height = min(atlas_width, bin_width), min(atlas_height, bin_height)
    atlas = Image.new("RGBA", (atlas_width, atlas_height), (0, 0, 0, 0))
    elements = []
    for index, source_path, image in loaded:
        placement = placement_by_id[index]
        if placement.rotation == 90:
            image = image.transpose(Image.Transpose.ROTATE_270)
        original = loaded[index - 1][2]
        expanded = _extruded_image(image, extrude)
        atlas.alpha_composite(expanded, (placement.x - extrude, placement.y - extrude))
        bounds = {"x": placement.x, "y": placement.y,
                  "width": placement.width, "height": placement.height}
        elements.append({
            "id": index,
            "source": source_path.name,
            "source_size": {"width": original.width, "height": original.height},
            "bounds": bounds,
            "uv": {"x": placement.x / atlas_width, "y": placement.y / atlas_height,
                   "width": placement.width / atlas_width,
                   "height": placement.height / atlas_height},
            "rotation": placement.rotation,
        })

    manifest_path = output_path.with_suffix(".json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    atlas.save(output_path, format="PNG")
    manifest = {
        "format": "uAtlasGen.AtlasManifest",
        "version": "1.1",
        "type": "texture-atlas",
        "atlas": {"file": output_path.name, "width": atlas_width,
                  "height": atlas_height, "padding": padding, "extrude": extrude},
        "settings": {
            "filling_position": filling_position,
            "allow_rotation": bool(allow_rotation),
            "max_size": {"width": bin_width, "height": bin_height},
            "auto_size": size is None,
        },
        "elements": elements,
    }
    write_manifest(manifest, manifest_path)
    return atlas.size, manifest_path, len(elements)


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Discover inputs, pack them, and write the atlas and manifest."""
    if args.padding < 0:
        parser.error("--padding must be zero or greater")
    if args.extrude < 0 or args.extrude > args.padding:
        parser.error("--extrude must be between zero and --padding")
    try:
        paths = discover_images(args.images, args.directory, args.recursive)
        size = parse_size(args.size) if args.size else None
        direction = DIRECTIONS[args.filling_position]
        dimensions, manifest_path, count = compose_atlas(
            paths, args.output_atlas, args.padding, args.allow_rotation, direction, size,
            args.extrude)
    except (OSError, ValueError, RuntimeError, UnidentifiedImageError) as exc:
        parser.error("could not create atlas: %s" % exc)
    print("Packed %d image(s) into %dx%d atlas." % (count, dimensions[0], dimensions[1]))
    print("Atlas:    %s" % args.output_atlas)
    print("Manifest: %s" % manifest_path)
