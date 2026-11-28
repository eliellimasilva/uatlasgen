"""Annotated texture-atlas preview command."""

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from uatlasgen.imaging.io import open_image


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register preview command arguments."""
    parser.add_argument("atlas", type=Path, help="Input atlas image")
    parser.add_argument("-m", "--manifest", type=Path, help="Atlas manifest path")
    parser.add_argument("-o", "--output", type=Path, help="Output preview PNG path")
    parser.add_argument("--no-labels", action="store_true", help="Hide element labels")


def render_preview(atlas_path: Path, manifest_path: Path, output_path: Path, labels: bool = True) -> Path:
    """Render element bounds and labels over a copy of the atlas."""
    try:
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("cannot read atlas manifest: %s" % exc) from exc
    if not isinstance(manifest, dict) or manifest.get("format") != "uAtlasGen.AtlasManifest":
        raise ValueError("unsupported or invalid atlas manifest")
    metadata, elements = manifest.get("atlas"), manifest.get("elements")
    if not isinstance(metadata, dict) or not isinstance(elements, list):
        raise ValueError("manifest must contain atlas metadata and elements")
    with open_image(atlas_path) as opened:
        image = opened.convert("RGBA")
        image.load()
    if image.size != (int(metadata.get("width", 0)), int(metadata.get("height", 0))):
        raise ValueError("atlas dimensions do not match manifest")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = ImageFont.load_default()
    for index, element in enumerate(elements, start=1):
        bounds = element.get("bounds") if isinstance(element, dict) else None
        if not isinstance(bounds, dict):
            raise ValueError("manifest element %d has invalid bounds" % index)
        try:
            x, y = int(bounds["x"]), int(bounds["y"])
            width, height = int(bounds["width"]), int(bounds["height"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("manifest element %d has invalid bounds" % index) from exc
        if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > image.width or y + height > image.height:
            raise ValueError("manifest element %d has out-of-range bounds" % index)
        color = (255, 64 + (index * 67) % 192, 32 + (index * 113) % 224, 255)
        draw.rectangle((x, y, x + width - 1, y + height - 1), outline=color, width=2)
        if labels:
            label = "%d: %s" % (index, element.get("source", index))
            box = draw.textbbox((0, 0), label, font=font)
            label_width, label_height = box[2] - box[0], box[3] - box[1]
            label_y = max(0, y - label_height - 4)
            draw.rectangle((x, label_y, x + label_width + 4, label_y + label_height + 4), fill=(0, 0, 0, 190))
            draw.text((x + 2, label_y + 2), label, font=font, fill=(255, 255, 255, 255))
    result = Image.alpha_composite(image, overlay)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.save(output_path, format="PNG")
    return output_path


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Render an annotated preview image."""
    manifest = args.manifest or args.atlas.with_suffix(".json")
    output = args.output or args.atlas.with_name(args.atlas.stem + ".preview.png")
    try:
        result = render_preview(args.atlas, manifest, output, not args.no_labels)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error("could not render atlas preview: %s" % exc)
    print("Preview: %s" % result)
