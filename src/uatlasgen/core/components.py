"""Connected-component detection for alpha-masked images."""

from array import array
from dataclasses import dataclass
from typing import Optional, Union

_INDEX_TYPECODE = "I" if array("I").itemsize >= 4 else "L"


@dataclass(frozen=True)
class Component:
    """A connected component represented by its pixel indices and bounds.

    ``indices`` stores pixel offsets compactly with :mod:`array`. Use
    :attr:`pixels` when a tuple is more convenient; it is computed on demand.
    """

    id: int
    indices: array
    x: int
    y: int
    width: int
    height: int

    @property
    def pixels(self) -> tuple[int, ...]:
        return tuple(self.indices)

    @property
    def pixel_count(self) -> int:
        return len(self.indices)


def _neighbors(index: int, width: int, height: int, connectivity: int):
    x, y = index % width, index // width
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


def _border_indices(width: int, height: int):
    """Yield indices of pixels touching the image border."""
    for x in range(width):
        yield x
        if height > 1:
            yield (height - 1) * width + x
    for y in range(1, height - 1):
        yield y * width
        if width > 1:
            yield y * width + width - 1


def _trim_python(
    alpha: Union[bytes, bytearray], width: int, height: int, threshold: int, connectivity: int, amount: int
) -> bytearray:
    """Erode foreground by ``amount`` pixels using a multi-source BFS.

    Distances are steps to the nearest background pixel, with the area outside
    the image counted as background. Pixels farther than ``amount`` survive.
    """
    total = width * height
    limit = amount + 1
    distance = array(_INDEX_TYPECODE, [limit]) * total
    queue = array(_INDEX_TYPECODE)
    for index in range(total):
        if alpha[index] <= threshold:
            distance[index] = 0
            queue.append(index)
    for index in _border_indices(width, height):
        if distance[index]:
            distance[index] = 1
            queue.append(index)
    head = 0
    while head < len(queue):
        current = queue[head]
        head += 1
        next_distance = distance[current] + 1
        if next_distance > amount:
            continue
        for neighbor in _neighbors(current, width, height, connectivity):
            if distance[neighbor] > next_distance:
                distance[neighbor] = next_distance
                queue.append(neighbor)
    trimmed = bytearray(total)
    for index in range(total):
        if distance[index] > amount:
            trimmed[index] = 255
    return trimmed


def _trim_scipy(
    alpha: Union[bytes, bytearray], width: int, height: int, threshold: int, connectivity: int, amount: int
) -> bytearray:
    import numpy as np
    from scipy import ndimage

    values = np.frombuffer(alpha, dtype=np.uint8).reshape((height, width))
    mask = values > threshold
    if connectivity == 8:
        structure = np.ones((3, 3), dtype=bool)
    else:
        structure = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=bool)
    trimmed = ndimage.binary_erosion(mask, structure=structure, iterations=amount, border_value=0)
    return bytearray((trimmed.astype(np.uint8) * 255).tobytes())


def _trim_edges(
    alpha: Union[bytes, bytearray],
    width: int,
    height: int,
    threshold: int,
    connectivity: int,
    amount: int,
    use_fast: Optional[bool],
) -> bytearray:
    if use_fast is False:
        return _trim_python(alpha, width, height, threshold, connectivity, amount)
    try:
        return _trim_scipy(alpha, width, height, threshold, connectivity, amount)
    except ImportError:
        if use_fast is True:
            raise
        return _trim_python(alpha, width, height, threshold, connectivity, amount)


def _detect_python(
    alpha: Union[bytes, bytearray], width: int, height: int, threshold: int, connectivity: int
) -> list[Component]:
    visited = bytearray(width * height)
    components: list[Component] = []
    for start, value in enumerate(alpha):
        if value <= threshold or visited[start]:
            continue
        visited[start] = 1
        stack, pixels = [start], array(_INDEX_TYPECODE)
        min_x = max_x = start % width
        min_y = max_y = start // width
        while stack:
            current = stack.pop()
            pixels.append(current)
            x, y = current % width, current // width
            min_x, max_x = min(min_x, x), max(max_x, x)
            min_y, max_y = min(min_y, y), max(max_y, y)
            for neighbor in _neighbors(current, width, height, connectivity):
                if not visited[neighbor] and alpha[neighbor] > threshold:
                    visited[neighbor] = 1
                    stack.append(neighbor)
        components.append(Component(len(components) + 1, pixels, min_x, min_y, max_x - min_x + 1, max_y - min_y + 1))
    return components


def _detect_scipy(
    alpha: Union[bytes, bytearray], width: int, height: int, threshold: int, connectivity: int
) -> list[Component]:
    import numpy as np
    from scipy import ndimage

    values = np.frombuffer(alpha, dtype=np.uint8).reshape((height, width))
    mask = values > threshold
    if connectivity == 8:
        structure = np.ones((3, 3), dtype=bool)
    else:
        structure = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=bool)
    labels, count = ndimage.label(mask, structure=structure)
    slices = ndimage.find_objects(labels)
    flat_labels = labels.ravel()
    order = np.argsort(flat_labels, kind="stable")
    sorted_labels = flat_labels[order]
    label_ids = np.arange(1, count + 1)
    starts = np.searchsorted(sorted_labels, label_ids, side="left")
    ends = np.searchsorted(sorted_labels, label_ids, side="right")
    components: list[Component] = []
    for label_id, start, end in zip(label_ids, starts, ends):
        bounds = slices[int(label_id) - 1]
        if bounds is None:
            continue
        y_slice, x_slice = bounds
        pixels = order[start:end]
        components.append(
            Component(
                len(components) + 1,
                array(_INDEX_TYPECODE, (int(index) for index in pixels)),
                int(x_slice.start),
                int(y_slice.start),
                int(x_slice.stop - x_slice.start),
                int(y_slice.stop - y_slice.start),
            )
        )
    return components


def detect_components(
    alpha: Union[bytes, bytearray],
    width: int,
    height: int,
    threshold: int = 0,
    connectivity: int = 8,
    use_fast: Optional[bool] = None,
    trim_edges: int = 0,
) -> list[Component]:
    """Find opaque connected regions. Alpha values <= threshold are background.

    When NumPy and SciPy are installed, ``use_fast=True`` (or the default
    ``None``) uses an optimized labeling path. The pure-Python fallback remains
    available and produces the same components with a different pixel order.

    ``trim_edges`` removes that many border pixels from every region before the
    regions are mapped, so bounds and pixel counts describe the trimmed shape.
    Thin bridges can disappear and a region can split into several components,
    which is what turns edge trimming into a distinct identification mode.
    """
    if width <= 0 or height <= 0:
        raise ValueError("Image dimensions must be positive")
    if len(alpha) != width * height:
        raise ValueError("Alpha buffer size does not match image dimensions")
    if not 0 <= threshold <= 255:
        raise ValueError("Threshold must be between 0 and 255")
    if connectivity not in (4, 8):
        raise ValueError("Connectivity must be 4 or 8")
    if trim_edges < 0:
        raise ValueError("Edge trim must be zero or greater")
    if trim_edges:
        alpha = _trim_edges(alpha, width, height, threshold, connectivity, trim_edges, use_fast)
        threshold = 0

    if use_fast is False:
        return _detect_python(alpha, width, height, threshold, connectivity)
    try:
        return _detect_scipy(alpha, width, height, threshold, connectivity)
    except ImportError:
        if use_fast is True:
            raise
        return _detect_python(alpha, width, height, threshold, connectivity)
