"""Extract individual images from a uAtlasGen texture atlas."""

from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePath

from PIL import Image

from uatlasgen.imaging.io import open_image


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register crop command arguments."""
    parser.add_argument("atlas", type=Path, help="Input atlas image")
    parser.add_argument("-m", "--manifest", type=Path,
                        help="Atlas manifest (defaults to atlas path with .json extension)")
    parser.add_argument("-o", "--output-dir", type=Path, default=Path("cropped"),
                        help="Directory for extracted PNG files (default: cropped)")


def _load_manifest(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("cannot read atlas manifest %s: %s" % (path, exc)) from exc
    if not isinstance(data, dict) or data.get("format") != "uAtlasGen.AtlasManifest":
        raise ValueError("unsupported or invalid atlas manifest")
    atlas, elements = data.get("atlas"), data.get("elements")
    if not isinstance(atlas, dict) or not isinstance(elements, list) or not elements:
        raise ValueError("manifest must contain atlas metadata and a non-empty elements list")
    try:
        width, height = int(atlas["width"]), int(atlas["height"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("manifest atlas dimensions are invalid") from exc
    if width <= 0 or height <= 0:
        raise ValueError("manifest atlas dimensions must be positive")
    return data


def extract_atlas(atlas_path: Path, manifest_path: Path, output_dir: Path) -> list[Path]:
    """Extract manifest elements as PNG images and undo clockwise rotations."""
    atlas_path, manifest_path, output_dir = Path(atlas_path), Path(manifest_path), Path(output_dir)
    manifest = _load_manifest(manifest_path)
    metadata = manifest["atlas"]
    with open_image(atlas_path) as opened:
        atlas = opened.convert("RGBA")
        atlas.load()
    if atlas.size != (int(metadata["width"]), int(metadata["height"])):
        raise ValueError(
            "atlas dimensions do not match manifest: image is %dx%d, manifest says %sx%s"
            % (atlas.width, atlas.height, metadata["width"], metadata["height"]))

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
        if x < 0 or y < 0 or width <= 0 or height <= 0:
            raise ValueError("manifest element %d has out-of-range bounds" % index)
        if x + width > atlas.width or y + height > atlas.height:
            raise ValueError("manifest element %d extends beyond atlas dimensions" % index)
        if rotation not in (0, 90):
            raise ValueError("manifest element %d uses unsupported rotation %d" % (index, rotation))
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
        prepared.append((x, y, width, height, rotation, output_name))

    output_dir.mkdir(parents=True, exist_ok=True)
    outputs = []
    for x, y, width, height, rotation, filename in prepared:
        image = atlas.crop((x, y, x + width, y + height))
        if rotation == 90:
            image = image.transpose(Image.Transpose.ROTATE_90)
        destination = output_dir / filename
        image.save(destination, format="PNG")
        outputs.append(destination)
    return outputs


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Extract atlas elements to an output directory."""
    manifest_path = args.manifest or args.atlas.with_suffix(".json")
    try:
        outputs = extract_atlas(args.atlas, manifest_path, args.output_dir)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error("could not extract atlas: %s" % exc)
    print("Extracted %d image(s) to %s." % (len(outputs), args.output_dir))
