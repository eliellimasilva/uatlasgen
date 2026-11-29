#!/usr/bin/env python3
"""Compare the pure-Python and SciPy connected-component implementations."""

import argparse
import random
import time

from uatlasgen.core.components import detect_components


def make_alpha(width: int, height: int, density: float) -> bytes:
    rng = random.Random(12345)
    return bytes(255 if rng.random() < density else 0 for _ in range(width * height))


def run(label: str, alpha: bytes, width: int, height: int, iterations: int, use_fast: bool) -> float:
    start = time.perf_counter()
    for _ in range(iterations):
        components = detect_components(alpha, width, height, connectivity=8, use_fast=use_fast)
    elapsed = time.perf_counter() - start
    print("%-8s %8.3f ms/run  (%d components)" % (label, elapsed * 1000 / iterations, len(components)))
    return elapsed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--width", type=int, default=512)
    parser.add_argument("--height", type=int, default=512)
    parser.add_argument("--density", type=float, default=0.35)
    parser.add_argument("--iterations", type=int, default=3)
    args = parser.parse_args()
    alpha = make_alpha(args.width, args.height, args.density)
    print("Image: %dx%d, density=%.2f, iterations=%d" % (args.width, args.height, args.density, args.iterations))
    python_time = run("python", alpha, args.width, args.height, args.iterations, False)
    try:
        scipy_time = run("scipy", alpha, args.width, args.height, args.iterations, True)
    except ImportError:
        print("scipy    unavailable; install uatlasgen[fast]")
        return
    if scipy_time > 0:
        print("Speedup: %.1fx" % (python_time / scipy_time))


if __name__ == "__main__":
    main()
