"""Input discovery for the collage command."""

import argparse
from pathlib import Path

from uatlasgen.imaging.io import open_image

SUPPORTED_EXTENSIONS = {".png", ".jxl"}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register collage command arguments."""
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("-i", "--images", nargs="+", type=Path,
                        help="Input image paths (PNG or JPEG XL)")
    inputs.add_argument("-d", "--directory", type=Path,
                        help="Directory from which input images are collected")
    parser.add_argument("-r", "--recursive", action="store_true",
                        help="Include images in nested directories (requires --directory)")
    parser.add_argument("-o", "--output-atlas", required=True, type=Path,
                        help="Output atlas image path")
    parser.add_argument("-f", "--filling-position", default="left-to-right",
                        choices=("0", "1", "2", "3", "left-to-right",
                                 "right-to-left", "top-to-bottom", "bottom-to-top"),
                        help="Preferred packing direction (default: left-to-right)")
    parser.add_argument("-p", "--padding", type=int, default=0,
                        help="Transparent spacing around packed images (default: 0)")
    parser.add_argument("-a", "--allow-rotation", action="store_true",
                        help="Allow 90-degree clockwise rotation")
    parser.add_argument("-s", "--size", metavar="WIDTHxHEIGHT",
                        help="Maximum atlas dimensions")


def discover_images(images=None, directory=None, recursive=False):
    """Return deterministic image paths from explicit files or a directory."""
    if images is not None and directory is not None:
        raise ValueError("use either --images or --directory, not both")
    if recursive and directory is None:
        raise ValueError("--recursive requires --directory")

    if images is not None:
        paths = [Path(item) for item in images]
    elif directory is not None:
        root = Path(directory)
        if not root.is_dir():
            raise ValueError("input directory does not exist: %s" % root)
        iterator = root.rglob("*") if recursive else root.iterdir()
        paths = sorted((item for item in iterator if item.is_file()
                        and item.suffix.lower() in SUPPORTED_EXTENSIONS),
                       key=lambda item: str(item).casefold())
    else:
        raise ValueError("provide --images or --directory")

    if not paths:
        raise ValueError("no supported images found (PNG and JPEG XL are supported)")

    validated = []
    for path in paths:
        if not path.is_file():
            raise ValueError("input file does not exist: %s" % path)
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise ValueError("unsupported image extension: %s" % path.suffix)
        validated.append(path)
    return validated


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Validate and inspect collage inputs; atlas rendering is a later stage."""
    if args.padding < 0:
        parser.error("--padding must be zero or greater")
    try:
        paths = discover_images(args.images, args.directory, args.recursive)
        for path in paths:
            with open_image(path) as image:
                image.verify()
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    parser.error("input discovery is implemented; atlas rendering is not implemented yet")
