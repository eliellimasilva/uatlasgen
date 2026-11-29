"""Texture atlas composition command."""

import argparse
from pathlib import Path

from PIL import UnidentifiedImageError

from uatlasgen.api import create_atlas
from uatlasgen.commands import reporting
from uatlasgen.core.atlas import (
    DIRECTIONS,
    FLIPS,
    ROTATIONS,
    compose_atlas,
    discover_images,
    parse_size,
)

__all__ = [
    "add_arguments",
    "add_packing_arguments",
    "compose_atlas",
    "discover_images",
    "parse_size",
    "run",
    "validate_packing_arguments",
]


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register collage command arguments."""
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument(
        "-i", "--images", nargs="+", type=Path, help="Input image paths (PNG, JPEG, JPEG XL, WebP, TGA, BMP, TIFF, GIF)"
    )
    inputs.add_argument("-d", "--directory", type=Path, help="Directory from which input images are collected")
    parser.add_argument(
        "-r", "--recursive", action="store_true", help="Include images in nested directories (requires --directory)"
    )
    add_packing_arguments(parser)
    reporting.add_argument(parser)


def add_packing_arguments(parser: argparse.ArgumentParser, *, include_jobs: bool = True) -> None:
    """Register the layout options shared by collage and atlas-from-components."""
    parser.add_argument("-o", "--output-atlas", required=True, type=Path, help="Output atlas PNG path")
    parser.add_argument(
        "-f",
        "--filling-position",
        default="left-to-right",
        choices=tuple(DIRECTIONS),
        help="Packing preference (default: left-to-right)",
    )
    parser.add_argument(
        "-p", "--padding", type=int, default=0, help="Spacing reserved around packed images (default: 0)"
    )
    parser.add_argument(
        "-e", "--extrude", type=int, default=0, help="Replicate edge pixels into reserved padding (default: 0)"
    )
    parser.add_argument(
        "-a", "--allow-rotation", action="store_true", help="Allow automatic 90-degree clockwise rotation while packing"
    )
    parser.add_argument(
        "--rotate", default="0", choices=tuple(ROTATIONS), help="Force a clockwise rotation before packing (default: 0)"
    )
    parser.add_argument("--flip", default="none", choices=FLIPS, help="Flip images before packing (default: none)")
    parser.add_argument("-t", "--trim", action="store_true", help="Trim transparent borders from each input image")
    parser.add_argument(
        "--trim-threshold",
        type=int,
        default=0,
        metavar="0-255",
        help="Alpha values <= this value are trimmed (default: 0)",
    )
    parser.add_argument("--pot", action="store_true", help="Round the output atlas dimensions up to powers of two")
    parser.add_argument(
        "-s", "--size", metavar="WIDTHxHEIGHT", help="Maximum atlas dimensions; output is trimmed to used bounds"
    )
    if include_jobs:
        parser.add_argument(
            "-j",
            "--jobs",
            type=int,
            default=1,
            help="Parallel image decoding workers; 0 uses the CPU count (default: 1)",
        )


def validate_packing_arguments(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Reject invalid packing option combinations before any work is done."""
    if args.padding < 0:
        parser.error("--padding must be zero or greater")
    if args.extrude < 0 or args.extrude > args.padding:
        parser.error("--extrude must be between zero and --padding")
    if not 0 <= args.trim_threshold <= 255:
        parser.error("--trim-threshold must be between 0 and 255")
    if getattr(args, "jobs", 0) < 0:
        parser.error("--jobs must be zero or greater")


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Discover inputs, pack them, and write the atlas and manifest."""
    validate_packing_arguments(args, parser)
    try:
        paths = discover_images(args.images, args.directory, args.recursive)
        size = parse_size(args.size) if args.size else None
        direction = DIRECTIONS[args.filling_position]
        result = create_atlas(
            args.output_atlas,
            paths,
            padding=args.padding,
            allow_rotation=args.allow_rotation,
            filling_position=direction,
            size=size,
            extrude=args.extrude,
            trim=args.trim,
            trim_threshold=args.trim_threshold,
            rotate=ROTATIONS[args.rotate],
            flip=args.flip,
            pot=args.pot,
            jobs=args.jobs,
        )
    except (OSError, ValueError, RuntimeError, UnidentifiedImageError) as exc:
        reporting.fail(args, parser, "collage", "could not create atlas: %s" % exc)
    if reporting.wants_json(args):
        reporting.emit(
            {
                "command": "collage",
                "ok": True,
                "count": result.count,
                "width": result.width,
                "height": result.height,
                "atlas": str(args.output_atlas),
                "manifest": str(result.manifest_path),
            }
        )
        return
    print("Packed %d image(s) into %dx%d atlas." % (result.count, result.width, result.height))
    print("Atlas:    %s" % args.output_atlas)
    print("Manifest: %s" % result.manifest_path)
