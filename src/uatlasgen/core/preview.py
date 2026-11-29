"""Annotated texture-atlas preview rendering.

This module contains the library-level implementation behind the ``preview``
command, without any ``argparse`` dependency.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from uatlasgen.core.manifest import load_atlas_manifest
from uatlasgen.imaging.io import open_image


def render_preview(
    atlas_path: str | Path,
    manifest_path: str | Path,
    output_path: str | Path,
    labels: bool = True,
) -> Path:
    """Render element bounds and labels over a copy of the atlas."""
    manifest = load_atlas_manifest(manifest_path, require_elements=False)
    metadata, elements = manifest["atlas"], manifest["elements"]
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
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    result.save(destination, format="PNG")
    return destination
