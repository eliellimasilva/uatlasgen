#!/usr/bin/env python3
"""Benchmark in-memory atlas composition with build_atlas."""

import argparse
import random
import time
import tracemalloc

from PIL import Image

import uatlasgen


def make_images(count: int, size: int, seed: int = 12345) -> list[Image.Image]:
    rng = random.Random(seed)
    images = []
    for _ in range(count):
        color = (rng.randrange(256), rng.randrange(256), rng.randrange(256), 255)
        images.append(Image.new("RGBA", (size, size), color))
    return images


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=128)
    parser.add_argument("--size", type=int, default=64)
    parser.add_argument("--padding", type=int, default=2)
    parser.add_argument("--extrude", type=int, default=0)
    parser.add_argument("--allow-rotation", action="store_true")
    parser.add_argument("--iterations", type=int, default=2)
    args = parser.parse_args()

    images = make_images(args.count, args.size)
    tracemalloc.start()
    started = time.perf_counter()
    result = None
    for _ in range(args.iterations):
        result = uatlasgen.build_atlas(
            images,
            padding=args.padding,
            extrude=args.extrude,
            allow_rotation=args.allow_rotation,
        )
    elapsed = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert result is not None
    print(
        "Images: %d x %dx%d, padding=%d, extrude=%d, iterations=%d"
        % (args.count, args.size, args.size, args.padding, args.extrude, args.iterations)
    )
    print("atlas: %dx%d, %d elements" % (result.width, result.height, result.count))
    print("build_atlas: %.3f ms/run" % (elapsed * 1000 / args.iterations))
    print("peak Python-traced memory: %.1f MiB (Pillow buffers excluded)" % (peak / (1024 * 1024)))


if __name__ == "__main__":
    main()
