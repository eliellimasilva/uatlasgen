#!/usr/bin/env python3
"""Benchmark component detection plus color-map generation (the create pipeline)."""

import argparse
import time
import tracemalloc

from PIL import Image, ImageDraw

import uatlasgen


def make_image(width: int, height: int, cell: int, gap: int) -> Image.Image:
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    colors = [(220, 40, 40, 255), (40, 120, 220, 255), (60, 180, 90, 255), (220, 170, 40, 255)]
    for row, y in enumerate(range(gap, height - gap, cell + gap)):
        for col, x in enumerate(range(gap, width - gap, cell + gap)):
            right = min(x + cell, width - gap) - 1
            bottom = min(y + cell, height - gap) - 1
            if right > x and bottom > y:
                draw.rectangle((x, y, right, bottom), fill=colors[(row + col) % len(colors)])
    return image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--width", type=int, default=1024)
    parser.add_argument("--height", type=int, default=1024)
    parser.add_argument("--cell", type=int, default=48, help="Size of each synthetic opaque block")
    parser.add_argument("--gap", type=int, default=8, help="Transparent gap between blocks")
    parser.add_argument("--iterations", type=int, default=3)
    parser.add_argument("--no-fast", action="store_true", help="Force the pure-Python labeling path")
    args = parser.parse_args()

    image = make_image(args.width, args.height, args.cell, args.gap)
    use_fast = False if args.no_fast else None
    tracemalloc.start()
    started = time.perf_counter()
    result = None
    for _ in range(args.iterations):
        result = uatlasgen.create_component_map(image, use_fast=use_fast)
    elapsed = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert result is not None
    print(
        "Image: %dx%d, %d components, iterations=%d"
        % (args.width, args.height, len(result.components), args.iterations)
    )
    print("create: %.3f ms/run" % (elapsed * 1000 / args.iterations))
    print("peak Python-traced memory: %.1f MiB (Pillow buffers excluded)" % (peak / (1024 * 1024)))


if __name__ == "__main__":
    main()
