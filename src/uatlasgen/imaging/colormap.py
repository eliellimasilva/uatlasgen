"""Color-map generation for detected image components."""

import colorsys
from typing import Optional

from PIL import Image

from uatlasgen.core.components import Component


def parse_background(value: Optional[str]):
    """Parse an RGB hex color (#RRGGBB or RRGGBB)."""
    if value is None:
        return None
    text = value[1:] if value.startswith("#") else value
    if len(text) != 6:
        raise ValueError("Background must be a 6-digit RGB hex color (RRGGBB)")
    try:
        rgb = tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError as exc:
        raise ValueError("Background must contain only hexadecimal digits") from exc
    return rgb + (255,)


def _component_colors(components: list[Component]) -> dict[int, tuple[int, int, int]]:
    """Generate deterministic, visually separated RGB identifiers."""
    result, used = {}, set()
    for component in components:
        step = 0
        while True:
            hue = ((component.id + step) * 0.618033988749895) % 1.0
            color = tuple(round(channel * 255) for channel in colorsys.hsv_to_rgb(hue, 0.85, 0.95))
            if color not in used:
                used.add(color)
                result[component.id] = color
                break
            step += 1
    return result


def create_color_map(source: Image.Image, components: list[Component], background=None):
    """Create an RGBA map, preserving source alpha inside each component."""
    rgba = source.convert("RGBA")
    fill = background if background is not None else (0, 0, 0, 0)
    output = Image.new("RGBA", rgba.size, fill)
    source_pixels, output_pixels = rgba.load(), output.load()
    width = rgba.width
    rgb_colors = _component_colors(components)
    hex_colors = {}
    for component in components:
        red, green, blue = rgb_colors[component.id]
        hex_colors[component.id] = "#%02X%02X%02X" % (red, green, blue)
        for index in component.pixels:
            x, y = index % width, index // width
            output_pixels[x, y] = (red, green, blue, source_pixels[x, y][3])
    return output, hex_colors
