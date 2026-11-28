"""MaxRects bin packing using the Best Short Side Fit heuristic."""

from dataclasses import dataclass
from typing import Hashable, Iterable


@dataclass(frozen=True)
class Rectangle:
    """An input rectangle with a stable caller-defined identifier."""
    id: Hashable
    width: int
    height: int


@dataclass(frozen=True)
class PackedRectangle:
    """A placed rectangle; coordinates refer to its unpadded image bounds."""
    id: Hashable
    x: int
    y: int
    width: int
    height: int
    rotation: int = 0


@dataclass(frozen=True)
class _FreeRectangle:
    x: int
    y: int
    width: int
    height: int


def _intersects(a, b):
    return not (b.x >= a.x + a.width or b.x + b.width <= a.x
                or b.y >= a.y + a.height or b.y + b.height <= a.y)


def _contains(a, b):
    return (b.x >= a.x and b.y >= a.y
            and b.x + b.width <= a.x + a.width
            and b.y + b.height <= a.y + a.height)


def _split_free_rectangles(free_rectangles, used):
    result = []
    for free in free_rectangles:
        if not _intersects(free, used):
            result.append(free)
            continue
        if used.x < free.x + free.width and used.x + used.width > free.x:
            if used.y > free.y and used.y < free.y + free.height:
                result.append(_FreeRectangle(free.x, free.y, free.width, used.y - free.y))
            if used.y + used.height < free.y + free.height:
                result.append(_FreeRectangle(
                    free.x, used.y + used.height, free.width,
                    free.y + free.height - (used.y + used.height)))
        if used.y < free.y + free.height and used.y + used.height > free.y:
            if used.x > free.x and used.x < free.x + free.width:
                result.append(_FreeRectangle(free.x, free.y, used.x - free.x, free.height))
            if used.x + used.width < free.x + free.width:
                result.append(_FreeRectangle(
                    used.x + used.width, free.y,
                    free.x + free.width - (used.x + used.width), free.height))
    result = [item for item in result if item.width > 0 and item.height > 0]
    pruned = []
    for index, item in enumerate(result):
        if any(index != other_index and _contains(other, item)
               for other_index, other in enumerate(result)):
            continue
        pruned.append(item)
    return pruned


def _direction_score(x, y, width, position):
    if position == 0:
        return (y, x)
    if position == 1:
        return (y, -x)
    if position == 2:
        return (x, y)
    return (x, -y)


def pack_rectangles(rectangles: Iterable[Rectangle], bin_width: int, bin_height: int,
                    padding: int = 0, allow_rotation: bool = False,
                    filling_position: int = 0) -> list[PackedRectangle]:
    """Pack rectangles into a fixed bin or raise ValueError if any do not fit.

    Padding is applied on all four sides of each image. Returned coordinates
    point to the image itself, not the padded allocation. Rotation is clockwise.
    """
    items = list(rectangles)
    if bin_width <= 0 or bin_height <= 0:
        raise ValueError("bin dimensions must be positive")
    if padding < 0:
        raise ValueError("padding must be zero or greater")
    if filling_position not in (0, 1, 2, 3):
        raise ValueError("filling_position must be 0, 1, 2, or 3")
    identifiers = [item.id for item in items]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("rectangle identifiers must be unique")
    for item in items:
        if item.width <= 0 or item.height <= 0:
            raise ValueError("rectangle dimensions must be positive")
        if item.width + 2 * padding > bin_width and (
                not allow_rotation or item.height + 2 * padding > bin_width):
            raise ValueError("could not fit rectangle %r: wider than the bin" % (item.id,))
        if item.height + 2 * padding > bin_height and (
                not allow_rotation or item.width + 2 * padding > bin_height):
            raise ValueError("could not fit rectangle %r: taller than the bin" % (item.id,))

    free_rectangles = [_FreeRectangle(0, 0, bin_width, bin_height)]
    placements = {}
    ordered = sorted(items, key=lambda item: (
        max(item.width, item.height), item.width * item.height), reverse=True)

    for item in ordered:
        candidates = []
        orientations = [(item.width, item.height, 0)]
        if allow_rotation and item.width != item.height:
            orientations.append((item.height, item.width, 90))
        for free in free_rectangles:
            for width, height, rotation in orientations:
                allocated_width = width + 2 * padding
                allocated_height = height + 2 * padding
                if allocated_width <= free.width and allocated_height <= free.height:
                    leftover_h = free.height - allocated_height
                    leftover_w = free.width - allocated_width
                    short_side, long_side = sorted((leftover_w, leftover_h))
                    score = (short_side, long_side) + _direction_score(
                        free.x, free.y, allocated_width, filling_position)
                    candidates.append((score, free, width, height, rotation,
                                       allocated_width, allocated_height))
        if not candidates:
            raise ValueError("could not fit rectangle %r into %dx%d bin" %
                             (item.id, bin_width, bin_height))
        _, free, width, height, rotation, allocated_width, allocated_height = min(
            candidates, key=lambda candidate: candidate[0])
        used = _FreeRectangle(free.x, free.y, allocated_width, allocated_height)
        placements[item.id] = PackedRectangle(
            item.id, used.x + padding, used.y + padding, width, height, rotation)
        free_rectangles = _split_free_rectangles(free_rectangles, used)

    return [placements[item.id] for item in items]
