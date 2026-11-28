"""Connected-component detection for alpha-masked images."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class Component:
    """A connected component represented by its pixel indices and bounds."""

    id: int
    pixels: tuple[int, ...]
    x: int
    y: int
    width: int
    height: int

    @property
    def pixel_count(self) -> int:
        return len(self.pixels)


def _neighbors(index: int, width: int, height: int, connectivity: int) -> Iterable[int]:
    x = index % width
    y = index // width
    if x > 0:
        yield index - 1
    if x + 1 < width:
        yield index + 1
    if y > 0:
        yield index - width
    if y + 1 < height:
        yield index + width
    if connectivity == 8:
        if x > 0 and y > 0:
            yield index - width - 1
        if x + 1 < width and y > 0:
            yield index - width + 1
        if x > 0 and y + 1 < height:
            yield index + width - 1
        if x + 1 < width and y + 1 < height:
            yield index + width + 1


def detect_components(
    alpha: bytes | bytearray,
    width: int,
    height: int,
    threshold: int = 0,
    connectivity: int = 8,
) -> list[Component]:
    """Find opaque connected regions. Alpha values <= threshold are background."""
    if width <= 0 or height <= 0:
        raise ValueError("Image dimensions must be positive")
    if len(alpha) != width * height:
        raise ValueError("Alpha buffer size does not match image dimensions")
    if not 0 <= threshold <= 255:
        raise ValueError("Threshold must be between 0 and 255")
    if connectivity not in (4, 8):
        raise ValueError("Connectivity must be 4 or 8")

    visited = bytearray(width * height)
    components: list[Component] = []

    for start, value in enumerate(alpha):
        if value <= threshold or visited[start]:
            continue

        visited[start] = 1
        stack = [start]
        pixels: list[int] = []
        min_x = max_x = start % width
        min_y = max_y = start // width

        while stack:
            current = stack.pop()
            pixels.append(current)
            x = current % width
            y = current // width
            min_x = min(min_x, x)
            max_x = max(max_x, x)
            min_y = min(min_y, y)
            max_y = max(max_y, y)

            for neighbor in _neighbors(current, width, height, connectivity):
                if not visited[neighbor] and alpha[neighbor] > threshold:
                    visited[neighbor] = 1
                    stack.append(neighbor)

        components.append(
            Component(
                id=len(components) + 1,
                pixels=tuple(pixels),
                x=min_x,
                y=min_y,
                width=max_x - min_x + 1,
                height=max_y - min_y + 1,
            )
        )

    return components
