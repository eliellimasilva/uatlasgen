"""Color-map generation for detected image components."""

from __future__ import annotations

import colorsys

from PIL import Image

from uatlasgen.core.components import Component


def parse_background(value: str | None) -> tuple[int, int, int, int] | None:
    """Parse an RGB hex color (#RRGGBB or RRGGBB)."""
    if value is None:
        return None
    text = value.removeprefix("#")
    if len(text) != 6:
        raise ValueError("Background must be a 6-digit RGB hex color (RRGGBB)")
    try:
        rgb = tuple(int(text[index:index + 2], 16) for index in (0, 2, 4))
    except ValueError as exc:
        raise ValueError("Background must contain only hexadecimal digits") from exc
    return (rgb[0], rgb[1], rgb[2], 255)


def _component_colors(components: list[Component]) -> dict[int, tuple[int, int, int]]:
    """Generate deterministic, visually separated RGB identifiers."""
    result: dict[int, tuple[int, int, int]] = {}
    used: set[tuple[int, int, int]] = set()
    for component in components:
        step = 0
        while True:
            hue = ((component.id + step) * 0.618033988749895) % 1.0
            rgb_float = colorsys.hsv_to_rgb(hue, 0.85, 0.95)
            color = tuple(round(channel * 255) for channel in rgb_float)
            if color not in used:
                used.add(color)
                result[component.id] = color
                break
            step += 1
    return result


def create_color_map(
    source: Image.Image,
    components: list[Component],
    background: tuple[int, int, int, int] | None = None,
) -> tuple[Image.Image, dict[int, str]]:
    """Create an RGBA map, preserving source alpha inside each component."""
    rgba = source.convert("RGBA")
    output = Image.new("RGBA", rgba.size, background or (0, 0, 0, 0))
    source_pixels = rgba.load()
    output_pixels = output.load()
    width, height = rgba.size
    rgb_colors = _component_colors(components)
    hex_colors: dict[int, str] = {}

    for component in components:
        red, green, blue = rgb_colors[component.id]
        hex_colors[component.id] = f"#{red:02X}{green:02X}{blue:02X}"
        for index in component.pixels:
            x = index % width
            y = index // width
            output_pixels[x, y] = (red, green, blue, source_pixels[x, y][3])

    return output, hex_colors
