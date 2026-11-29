"""Color-map generation for detected image components."""

import colorsys
from typing import Optional

from PIL import Image

from uatlasgen.core.components import Component


def parse_background(value: Optional[str]) -> Optional[tuple[int, int, int, int]]:
    """Parse an RGB hex color (#RRGGBB or RRGGBB)."""
    if value is None:
        return None
    text = value[1:] if value.startswith("#") else value
    if len(text) != 6:
        raise ValueError("Background must be a 6-digit RGB hex color (RRGGBB)")
    try:
        red, green, blue = (int(text[index : index + 2], 16) for index in (0, 2, 4))
    except ValueError as exc:
        raise ValueError("Background must contain only hexadecimal digits") from exc
    return (red, green, blue, 255)


def _component_colors(components: list[Component], reserved: tuple[int, int, int]) -> dict[int, tuple[int, int, int]]:
    """Generate deterministic, visually separated RGB identifiers.

    ``reserved`` (the background fill color) is never assigned to a component:
    otherwise background pixels inside a component's bounds would be
    indistinguishable from the component itself and would be extracted too.
    """
    result: dict[int, tuple[int, int, int]] = {}
    used: set[tuple[int, int, int]] = {reserved}
    for component in components:
        step = 0
        while True:
            hue = ((component.id + step) * 0.618033988749895) % 1.0
            red, green, blue = (round(channel * 255) for channel in colorsys.hsv_to_rgb(hue, 0.85, 0.95))
            color = (red, green, blue)
            if color not in used:
                used.add(color)
                result[component.id] = color
                break
            step += 1
    return result


def _hex_color(color: tuple[int, int, int]) -> str:
    red, green, blue = color
    return "#%02X%02X%02X" % (red, green, blue)


def _create_color_map_python(
    rgba: Image.Image, components: list[Component], fill: tuple[int, int, int, int]
) -> tuple[Image.Image, dict[int, str]]:
    output = Image.new("RGBA", rgba.size, fill)
    output_pixels = output.load()
    if output_pixels is None:
        raise RuntimeError("could not access output image pixels")
    alpha = rgba.getchannel("A").tobytes()
    width = rgba.width
    rgb_colors = _component_colors(components, fill[:3])
    hex_colors = {}
    for component in components:
        red, green, blue = rgb_colors[component.id]
        hex_colors[component.id] = _hex_color((red, green, blue))
        for index in component.indices:
            x, y = index % width, index // width
            output_pixels[x, y] = (red, green, blue, alpha[index])
    return output, hex_colors


def _create_color_map_numpy(
    rgba: Image.Image, components: list[Component], fill: tuple[int, int, int, int]
) -> tuple[Image.Image, dict[int, str]]:
    import numpy as np

    pixels = np.asarray(rgba)
    output = np.empty_like(pixels)
    output[...] = fill
    flat = output.reshape(-1, 4)
    alpha = pixels.reshape(-1, 4)[:, 3]
    rgb_colors = _component_colors(components, fill[:3])
    hex_colors = {}
    for component in components:
        red, green, blue = rgb_colors[component.id]
        hex_colors[component.id] = _hex_color((red, green, blue))
        dtype = np.uint32 if component.indices.itemsize == 4 else np.uint64
        indices = np.frombuffer(component.indices, dtype=dtype)
        flat[indices, 0] = red
        flat[indices, 1] = green
        flat[indices, 2] = blue
        flat[indices, 3] = alpha[indices]
    return Image.fromarray(output), hex_colors


def create_color_map(
    source: Image.Image,
    components: list[Component],
    background=None,
    use_fast: Optional[bool] = None,
):
    """Create an RGBA map, preserving source alpha inside each component.

    ``use_fast`` selects the NumPy-vectorized painting path; ``None`` uses it
    when NumPy is importable and falls back to pure Python otherwise. Both paths
    produce identical pixels and component colors.
    """
    rgba = source.convert("RGBA")
    fill = background if background is not None else (0, 0, 0, 0)
    if use_fast is False:
        return _create_color_map_python(rgba, components, fill)
    try:
        return _create_color_map_numpy(rgba, components, fill)
    except ImportError:
        if use_fast is True:
            raise
        return _create_color_map_python(rgba, components, fill)
